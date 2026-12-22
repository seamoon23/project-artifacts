# project-artifacts

레거시 웹 프로젝트(eGovFrame / Spring + MyBatis)에서 **SI 표준 산출물**을 뽑아내고,
호출할 때마다 이전 상태와 비교해 **변경이 있을 때만 버전을 올리는** Claude 스킬 + CLI 도구.

- ERD (Mermaid)
- 테이블정의서 / 컬럼정의서 / 코드정의서 (xlsx)
- 프로그램설명서 (URL ↔ Controller ↔ Service ↔ DAO ↔ SQL ↔ 화면 ↔ 사용테이블, xlsx)

DB: MariaDB / MySQL / Oracle / Cubrid / CSV(수동 추출분)

## 왜 만들었나

기존 DB 문서화 도구(tbls, SchemaSpy 등)는 스키마 문서까지는 잘 만들지만,
국내 SI 제출 양식(테이블정의서·컬럼정의서·코드정의서·프로그램설명서)과
**산출물 버전 관리**를 다루지 않는다. 그 간극을 메운다.

## 설치

```bash
git clone https://github.com/seamoon23/project-artifacts.git
pip install openpyxl PyYAML
# DB 벤더별 (필요한 것만)
pip install pymysql          # MariaDB / MySQL
pip install oracledb         # Oracle (thin 모드, JDK 불필요)
pip install JayDeBeApi       # Cubrid (JDBC 드라이버 jar 별도 필요)
```

Claude 스킬로 쓰려면 저장소를 `~/.claude/skills/project-artifacts/` 로 두거나 심볼릭 링크한다.

## 사용

```bash
# 1) 설정 배치
mkdir -p <프로젝트루트>/docs/산출물
cp templates/artifacts.yml <프로젝트루트>/docs/산출물/.artifacts.yml
$EDITOR <프로젝트루트>/docs/산출물/.artifacts.yml

# 2) 갱신 (비밀번호는 ARTIFACTS_DB_PASSWORD 환경변수로 미리 넣는다. 입력 방법은 SKILL.md 의 "DB 비밀번호")
python scripts/run.py --root <프로젝트루트>      # macOS·Linux 는 python3
```

| 옵션 | 설명 |
|---|---|
| `--dry-run` | 변경 내역만 출력. 산출물 폴더에 아무것도 쓰지 않음(중간 파일은 OS 임시 폴더에 쓰고 삭제) |
| `--skip-db` | DB 접속 없이 기존 스냅샷으로 문서만 재생성 |
| `--skip-program` | 소스 스캔 생략 |

종료코드: `0` 갱신함 · `10` 변경 없음 · `1` 오류 → CI에서 `10` 은 성공으로 처리할 것.

## 버전 규칙

| 등급 | 사유 |
|---|---|
| MAJOR | 테이블·컬럼 삭제, PK 변경, 타입 변경, 길이 축소, NOT NULL 신설, 코드그룹 삭제 |
| MINOR | 테이블·컬럼 추가, 인덱스·FK 추가, 길이 확대, 코드그룹 추가 |
| PATCH | 주석·설명 변경, 기본값 변경, 코드값 추가/명칭 변경, 인덱스·FK 삭제, 프로그램 추가·삭제·추적값 변경 |

변경이 없으면 파일을 다시 쓰지 않는다(재생성으로 인한 무의미한 diff 방지).
스키마가 그대로여도 소스 스캔 결과(`_program.json`)가 달라지면 PATCH 로 갱신한다.
스캔 실패·`--skip-program`·스캔 0건(이전엔 있었음)이면 프로그램은 비교하지 않는다.

## 생성 결과

```
docs/산출물/
├── .artifacts.yml                       # 설정 + 현재 버전
├── _snapshot.json                       # 다음 비교 기준 (스키마)
├── _program.json                        # 다음 비교 기준 (프로그램 목록)
├── CHANGELOG.md                         # 버전별 추가/변경/삭제
├── myproject_테이블정의서_v1.2.0.xlsx
├── myproject_컬럼정의서_v1.2.0.xlsx          # + 주석누락 시트
├── myproject_코드정의서_v1.2.0.xlsx
├── myproject_프로그램설명서_v1.2.0.xlsx      # + 미확인 시트
├── erd_v1.2.0.mmd                       # 40개 초과 시 도메인별 분할
└── _history/v1.1.0/                     # 이전 산출물
```

## 스크립트 구성

| 파일 | 역할 | 단독 실행 |
|---|---|---|
| `scripts/run.py` | 전체 오케스트레이션 | ✔ |
| `scripts/collect_schema.py` | DB/CSV → 정규화 스냅샷 JSON | ✔ |
| `scripts/scan_program.py` | 소스 → 프로그램 목록 JSON | ✔ |
| `scripts/diff_snapshot.py` | 스냅샷 비교 + semver 판정 + CHANGELOG | ✔ |
| `scripts/build_docs.py` | 스냅샷+프로그램 → xlsx/ERD | ✔ |

## 설계 원칙

- **추측하지 않는다.** 컬럼 주석이 없으면 논리명을 비우고 `주석누락` 시트에 남긴다.
  프로그램 추적이 끊기면 `미확인` 시트에 사유를 남긴다.
- FK 제약이 없는 레거시 스키마는 `컬럼명 = 다른 테이블 PK` 규칙으로 관계를 **추정**하되,
  ERD에 점선으로 구분 표기하고 범례에 검수 대상임을 명시한다.
- 비밀번호는 인자로 받지 않는다. `ARTIFACTS_DB_PASSWORD` 환경변수만 사용하며
  설정 파일·산출물·로그에 기록하지 않는다.
- 원본 소스는 수정하지 않는다. 쓰기는 `docs/산출물/` 아래로 한정한다.

## 테스트

```bash
bash tests/run_test.sh
```

픽스처 프로젝트로 최초 생성 → 무변경 재실행(파일 미변경 + 종료코드 10)
→ 스키마 변경 감지(MAJOR 승격, 이전본 보관, CHANGELOG 기록) → 프로그램 추적 정확도를 검증한다.
이어서 `tests/test_regressions.py`(표준 라이브러리 unittest)로 동명 클래스·동명 JSP 구분,
콤마 조인 테이블, 소스만 바뀐 경우 PATCH 갱신, `--dry-run` 무변경, 스캔 0건 보호를 검증한다.

## 제약

- Cubrid는 컬럼 주석을 지원하지 않는 버전이 있어 논리명이 비어 나올 수 있다.
- Oracle 12c 미만은 `DATA_DEFAULT`(LONG) 추출이 CLI 경로에서 깨질 수 있다.
- 소스 스캔은 정규식 기반이다. 어노테이션 상수 참조, 동적 프록시, 리플렉션 호출은 추적되지 않는다.
- 동명 클래스는 import·패키지로, 동명 JSP는 경로로 구분한다. 그래도 구분되지 않으면 추측하지 않는다
  (추적은 `미확인`, 화면은 뷰 이름 그대로).
- 콤마 조인은 `FROM` 바로 뒤 목록만 본다. 동적 태그(`<if>`) 안이나 `FROM (서브쿼리) X, T` 의 `T` 는 빠질 수 있다.

## 관련 스킬 (project-* 세트)

- [project-workspace-setup](https://github.com/seamoon23/project-workspace-setup) — 저장소 3분할(dev/docs/works) 구조 셋팅. 이 스킬의 출력 폴더 `docs/산출물/`은 3분할의 `docs/`(git 추적) 아래에 놓이도록 설계됨.
- [project-md-slim](https://github.com/seamoon23/project-md-slim) — 비대해진 지침 문서(`PROJECT.md` 또는 `CLAUDE.md`)를 핵심 규칙 + 참조 문서로 분할.
- [project-dev-tomcat](https://github.com/seamoon23/project-dev-tomcat) — 프로젝트별 로컬 Tomcat 인스턴스를 만들고(포트 자동 분리) 빌드·배포·기동·로그를 `tc` 한 명령으로 관리. Windows 전용.
- [project-stack-guide](https://github.com/seamoon23/project-stack-guide) — 코드·설정을 스캔해 적용 기술 명세와 학습 가이드를 탭형 HTML 한 장으로 생성. **제출용이 아니라 이해용** 문서이므로 이 스킬(발주처 제출 양식)과 독자가 다르다.

다섯 스킬은 실행 의존성 없이 독립 동작한다. 순서로는 셋팅(workspace-setup) → 지침 유지(md-slim) → 산출물 유지(artifacts) → 기술 복기(stack-guide)이고, 로컬 기동·배포(dev-tomcat)는 어느 단계에서든 병행한다.

## 라이선스

MIT
