# -*- coding: utf-8 -*-
"""회귀 테스트.

scan_program : 동명 클래스(다른 패키지) · 동명 JSP(다른 경로) · 콤마 조인 테이블
run.py       : 소스만 바뀌어도 PATCH 갱신 · --dry-run 은 산출물 폴더 무변경 · 스캔 0건 보호

실행: python3 -m unittest discover -s tests -p 'test_*.py'
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(os.path.dirname(HERE), "scripts")
FIXTURE = os.path.join(HERE, "fixture")
sys.path.insert(0, SCRIPTS)

import diff_snapshot  # noqa: E402
import scan_program  # noqa: E402


def write(root, rel, text):
    path = os.path.join(root, *rel.split("/"))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


CONTROLLER = """package kr.co.@M@.web;

import org.springframework.stereotype.Controller;
import org.springframework.web.bind.annotation.RequestMapping;
import kr.co.@M@.service.MainService;

@Controller
@RequestMapping("/@M@")
public class MainController {

    private MainService mainService;

    /** @M@ 메인 */
    @RequestMapping("/main.do")
    public String main() {
        mainService.select();
        return "@M@/main";
    }
}
"""
SERVICE = """package kr.co.@M@.service;

public interface MainService {
    Object select();
}
"""
SERVICE_IMPL = """package kr.co.@M@.service.impl;

import kr.co.@M@.service.MainService;

public class MainServiceImpl implements MainService {

    public Object select() {
        return selectList("@M@.select");
    }
}
"""
MAPPER = """<?xml version="1.0" encoding="UTF-8"?>
<mapper namespace="@M@">
    <select id="select">SELECT * FROM TB_@U@</select>
</mapper>
"""
VIEW_CONTROLLER = """package kr.co.v.web;

@Controller
public class ViewController {

    @RequestMapping("/board/list.do")
    public String board() { return "board/list"; }

    @RequestMapping("/admin/board/list.do")
    public String adminBoard() { return "admin/board/list"; }

    @RequestMapping("/notice/list.do")
    public String notice() { return "notice/list"; }

    @RequestMapping("/cmm/main.do")
    public String cmmMain() { return "cmm/main"; }

    @RequestMapping("/dup.do")
    public String dup() { return "x/dup"; }
}
"""
JOIN_MAPPER = """<?xml version="1.0" encoding="UTF-8"?>
<mapper namespace="t">
    <select id="comma">
        SELECT A.X, B.Y
          FROM TB_A A, TB_B B, TB_C C
         WHERE A.K = B.K AND B.K = C.K
         GROUP BY A.X, B.Y
    </select>
    <select id="noise">
        SELECT NVL(A.X, '--') X /* , TB_X */
          FROM TB_D A, TB_E B -- , TB_Y
         WHERE A.K = B.K
    </select>
    <select id="func">
        SELECT * FROM TB_F F, TABLE(FN_SPLIT(#{ids}, ',')) T
    </select>
    <select id="sub">
        SELECT * FROM TB_G G, (SELECT K, V FROM TB_H) H WHERE G.K = H.K
    </select>
</mapper>
"""


class ScanProgramTest(unittest.TestCase):

    def setUp(self):
        self.root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.root, True)

    def test_same_class_name_in_two_packages(self):
        for m in ("a", "b"):
            sub = lambda s: s.replace("@M@", m).replace("@U@", m.upper())  # noqa: E731
            bom = "﻿" if m == "b" else ""  # 메모장 등으로 저장한 BOM 파일도 package 인식
            write(self.root, "java/{}/web/MainController.java".format(m), bom + sub(CONTROLLER))
            write(self.root, "java/{}/service/MainService.java".format(m), sub(SERVICE))
            write(self.root, "java/{}/service/impl/MainServiceImpl.java".format(m),
                  sub(SERVICE_IMPL))
            write(self.root, "resources/mapper/{}_SQL.xml".format(m), sub(MAPPER))
        by = {p["url"]: p for p in scan_program.scan(self.root)["programs"]}
        self.assertEqual(sorted(by), ["/a/main.do", "/b/main.do"])
        for m in ("a", "b"):
            p = by["/{}/main.do".format(m)]
            self.assertEqual(p["program_id"], "kr.co.{}.web.MainController#main".format(m))
            self.assertEqual(p["service"], "kr.co.{}.service.MainService#select".format(m))
            self.assertEqual(p["sql_id"], "{}.select".format(m))
            self.assertEqual(p["tables"], ["TB_" + m.upper()])

    def test_same_jsp_name_resolved_by_path(self):
        write(self.root, "java/v/web/ViewController.java", VIEW_CONTROLLER)
        for rel in ("board/list", "admin/board/list", "notice/list", "egov/cmm/main"):
            write(self.root, "webapp/WEB-INF/jsp/{}.jsp".format(rel), "")
        for mod in ("m1", "m2"):  # 모듈 두 곳에 같은 경로 → 모호
            write(self.root, "{}/webapp/WEB-INF/jsp/x/dup.jsp".format(mod), "")
        view = {p["url"]: p["view"] for p in scan_program.scan(self.root)["programs"]}
        jsp = "webapp/WEB-INF/jsp/"
        self.assertEqual(view["/board/list.do"], jsp + "board/list.jsp")
        self.assertEqual(view["/admin/board/list.do"], jsp + "admin/board/list.jsp")
        self.assertEqual(view["/notice/list.do"], jsp + "notice/list.jsp")
        self.assertEqual(view["/cmm/main.do"], jsp + "egov/cmm/main.jsp")  # 뷰 루트가 달라도 끝경로 유일
        self.assertEqual(view["/dup.do"], "x/dup")  # 추측하지 않고 뷰명 그대로

    def test_comma_join_tables(self):
        write(self.root, "mapper/t_SQL.xml", JOIN_MAPPER)
        idx = scan_program.index_mybatis(self.root)
        self.assertEqual(idx["t.comma"]["tables"], ["TB_A", "TB_B", "TB_C"])
        self.assertEqual(idx["t.noise"]["tables"], ["TB_D", "TB_E"])  # 주석·'--' 문자열 무시
        self.assertEqual(idx["t.func"]["tables"], ["TB_F"])  # TABLE(...) 함수는 테이블 아님
        self.assertEqual(idx["t.sub"]["tables"], ["TB_G", "TB_H"])  # 서브쿼리 컬럼 K, V 오탐 없음


class DiffProgramsTest(unittest.TestCase):

    @staticmethod
    def prog(**kv):
        p = {"url": "/u/list.do", "http_method": "GET", "program_id": "UController#list",
             "program_name": "목록", "view": "webapp/WEB-INF/jsp/u/list.jsp",
             "source_file": "java/u/UController.java", "tables": ["TB_U"]}
        p.update(kv)
        return p

    def diff(self, old, new):
        ch = {"added": [], "changed": [], "removed": [], "level": "NONE"}
        return diff_snapshot.diff_programs(old, new, ch)

    def test_windows_backslash_paths_are_same(self):
        old = [self.prog(view="webapp\\WEB-INF\\jsp\\u\\list.jsp",
                         source_file="java\\u\\UController.java")]
        ch = self.diff(old, [self.prog()])
        self.assertEqual(ch["level"], "NONE")
        self.assertEqual(ch["changed"], [])

    def test_field_change_is_patch(self):
        ch = self.diff([self.prog()], [self.prog(tables=["TB_U", "TB_V"])])
        self.assertEqual(ch["level"], "PATCH")
        self.assertEqual(ch["changed"][0]["target"], "GET /u/list.do")
        self.assertEqual(ch["changed"][0]["detail"], "사용테이블: TB_U → TB_U,TB_V")


class RunChangeDetectionTest(unittest.TestCase):
    """픽스처 복사본에서 run.py 실행."""

    def setUp(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        self.root = os.path.join(tmp, "proj")
        shutil.copytree(FIXTURE, self.root, ignore=shutil.ignore_patterns(
            "*.xlsx", "erd_*", "_*.json", "_history", "CHANGELOG.md", "_changelog.part.md"))
        self.out = os.path.join(self.root, "docs", "산출물")
        self.cfg = os.path.join(self.out, ".artifacts.yml")
        self.set_cfg(version="0.0.0")
        self.ctl = os.path.join(self.root, "src", "main", "java", "kr", "co", "sample", "web",
                                "UserController.java")
        self.tmpdir = os.path.join(tmp, "tmp")  # run.py 의 임시 폴더 (dry-run 정리 확인용)
        os.makedirs(self.tmpdir)

    # -- helpers ---------------------------------------------------------
    def set_cfg(self, **kv):
        with open(self.cfg, encoding="utf-8") as f:
            cfg = yaml.safe_load(f)
        cfg.update(kv)
        with open(self.cfg, "w", encoding="utf-8") as f:
            yaml.safe_dump(cfg, f, allow_unicode=True, sort_keys=False)

    def version(self):
        with open(self.cfg, encoding="utf-8") as f:
            return str(yaml.safe_load(f)["version"])

    def run_py(self, *args, encoding="utf-8", errors="replace"):
        env = dict(os.environ, PYTHONIOENCODING=encoding,
                   TMPDIR=self.tmpdir, TEMP=self.tmpdir, TMP=self.tmpdir)
        p = subprocess.Popen([sys.executable, os.path.join(SCRIPTS, "run.py"), "--root", self.root]
                             + list(args), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env)
        out = p.communicate()[0].decode("utf-8", errors)
        return p.returncode, out

    def state(self):
        """산출물 폴더 전체의 (크기, mtime, 해시). 다시 쓰기만 해도 달라진다."""
        res = {}
        for base, _, files in os.walk(self.out):
            for fn in files:
                path = os.path.join(base, fn)
                with open(path, "rb") as f:
                    digest = hashlib.sha1(f.read()).hexdigest()
                st = os.stat(path)
                res[os.path.relpath(path, self.out)] = (st.st_size, st.st_mtime_ns, digest)
        return res

    def read(self, path):
        with open(path, encoding="utf-8") as f:
            return f.read()

    def edit_source(self, fn):
        src = fn(self.read(self.ctl))
        with open(self.ctl, "w", encoding="utf-8") as f:
            f.write(src)

    def add_method(self, name, url):
        def fn(src):
            i = src.rstrip().rfind("}")
            return src[:i] + ('    @RequestMapping("{}")\n    public String {}() {{\n'
                              '        return "user/{}";\n    }}\n').format(url, name, name) + src[i:]
        self.edit_source(fn)

    # -- tests -----------------------------------------------------------
    def test_source_change_and_dry_run(self):
        rc, out = self.run_py()
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.version(), "0.1.0")
        rc, out = self.run_py()
        self.assertEqual(rc, 10, out)

        # 1) 스키마는 그대로, 컨트롤러 메서드만 추가 → PATCH
        self.add_method("deleteUser", "/delete.do")
        rc, out = self.run_py()
        self.assertEqual(rc, 0, out)
        self.assertEqual(self.version(), "0.1.1")
        self.assertIn("- 프로그램 `ALL /user/delete.do`", self.read(os.path.join(self.out, "CHANGELOG.md")))
        prog = json.loads(self.read(os.path.join(self.out, "_program.json")))
        self.assertIn("/user/delete.do", {p["url"] for p in prog["programs"]})
        self.assertFalse(os.path.exists(os.path.join(self.out, "_program.new.json")))
        self.assertTrue(os.path.exists(os.path.join(self.out, "_history", "v0.1.0", "_program.json")))
        self.assertTrue(os.path.exists(os.path.join(self.out, "sample_프로그램설명서_v0.1.1.xlsx")))
        rc, out = self.run_py()
        self.assertEqual(rc, 10, out)

        # 2) --dry-run, 변경 있음 → 내역만 출력, 산출물 폴더·임시 폴더 무변경
        saved = self.read(self.ctl)
        self.add_method("updateUser", "/update.do")
        self.edit_source(lambda s: s.replace("사용자 목록 조회", "사용자 목록 검색"))
        before = self.state()
        rc, out = self.run_py("--dry-run")
        self.assertEqual(rc, 0, out)
        self.assertIn("ALL /user/update.do", out)
        self.assertIn("프로그램명: 사용자 목록 조회 → 사용자 목록 검색", out)
        self.assertEqual(self.state(), before)
        self.assertEqual(os.listdir(self.tmpdir), [])
        self.assertEqual(self.version(), "0.1.1")

        # 3) --dry-run, 변경 없음 → 종료코드 10, 무변경
        self.edit_source(lambda s: saved)
        rc, out = self.run_py("--dry-run")
        self.assertEqual(rc, 10, out)
        self.assertEqual(self.state(), before)
        self.assertEqual(os.listdir(self.tmpdir), [])

    def test_empty_scan_does_not_remove_programs(self):
        rc, out = self.run_py()
        self.assertEqual(rc, 0, out)
        before = self.state()
        self.set_cfg(source_root="no_such_dir")  # 오설정 → 스캔 0건
        cfg_text = self.read(self.cfg)
        rc, out = self.run_py()
        self.assertEqual(rc, 10, out)
        self.assertIn("소스 스캔 0건", out)
        after = self.state()
        for fn in (".artifacts.yml", "_changes.json"):  # 테스트가 바꾼 설정, 매 실행 기록되는 중간 파일
            before.pop(fn)
            after.pop(fn)
        self.assertEqual(after, before)
        self.assertEqual(self.read(self.cfg), cfg_text)

    def test_piped_output_on_korean_windows(self):
        """기본 출력이 cp949 여도 '—' 에서 멈추지 않고, 하위 스크립트까지 UTF-8 로만 출력한다."""
        cp949 = dict(encoding="cp949", errors="strict")
        rc, out = self.run_py(**cp949)
        self.assertEqual(rc, 0, out)
        self.add_method("deleteUser", "/delete.do")
        rc, out = self.run_py("--dry-run", **cp949)
        self.assertEqual(rc, 0, out)
        self.assertIn("- 프로그램 `ALL /user/delete.do` — ", out)
        self.set_cfg(source_root="no_such_dir")
        rc, out = self.run_py("--dry-run", **cp949)
        self.assertEqual(rc, 10, out)
        self.assertIn("소스 스캔 0건", out)


if __name__ == "__main__":
    unittest.main()
