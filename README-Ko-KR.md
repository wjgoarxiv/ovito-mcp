<p align="center"><img src="./cover.png" width="100%" /></p>

<h1 align="center">ovito-mcp</h1>
<p align="center">
  <em>LLM을 위한 분자동역학 분석 만능 도구. GROMACS·LAMMPS 궤적을 헤드리스 인프로세스 OVITO로 다루고, 다른 어디에서도 볼 수 없는 클라스레이트 하이드레이트 케이지 분석까지 갖췄습니다.</em>
</p>
<p align="center">
  <a href="#빠른-시작">빠른 시작</a> · <a href="#왜-ovito-mcp인가">왜</a> · <a href="#기능">기능</a> · <a href="./docs/TOOLS.md">도구</a> · <a href="./README.md">English</a>
</p>
<p align="center">
  <img src="https://img.shields.io/badge/license-MIT-blue" />
  <img src="https://img.shields.io/badge/python-3.11+-green" />
  <img src="https://img.shields.io/badge/OVITO-3.15+-orange" />
  <img src="https://img.shields.io/badge/MCP-FastMCP-blueviolet" />
</p>

---

> [!NOTE]
> **ovito-mcp**는 OVITO를 LLM이 직접 다룰 수 있는 도구로 바꿔줍니다. GROMACS `.gro`/`.xtc`나 LAMMPS
> 덤프 파일을 지정하고 자연어로 요청하면 RDF, 구조 유형 판별, 렌더링 스냅샷은 물론 하이드레이트 케이지
> 분석까지 수행합니다. OVITO의 파이썬 모듈을 **헤드리스 인프로세스**로 실행하므로 GUI나 소켓이 필요 없고,
> 노트북, 클러스터, CI 어디서든 동작합니다.

## 실제 동작 화면

<p align="center"><img src="./assets/demo.gif" width="70%" alt="ovito-mcp가 자연어 요청으로 sII 하이드레이트 케이지를 식별하는 모습" /></p>

<p align="center"><em>실제 실행 장면입니다. 자연어 요청 → MCP 도구 호출 → OVITO가 sII 케이지를 식별하고
(<b>5¹²×128</b> + <b>5¹²6⁴×64</b>, F4 = 0.965) 헤드리스로 레이트레이싱합니다. 위의 수치와 렌더는 모두
엔진에서 그대로 나온 값입니다 (<a href="./demo/">제작 방법</a>).</em></p>

## 왜 ovito-mcp인가?

다른 분자 시각화 MCP는 모두 **실행 중인 GUI에 localhost 소켓으로 연결**합니다. 이 방식은 불안정하고
세션이 하나뿐이며, 헤드리스 노드에서는 아예 쓸 수 없습니다. ovito-mcp는 OVITO를 **인프로세스**로
임포트하고, 여기에 어떤 시각화 서버에도 없는 분석 계층까지 얹습니다.

| | 소켓-GUI 시각화 MCP | **ovito-mcp** |
|---|---|---|
| 실행 | 라이브 GUI에 TCP 연결 | **헤드리스 인프로세스** — 클러스터/CI 지원 |
| 설치 | 무거운 GUI 앱 | **`pip install ovito`** |
| 분석 | 렌더 + 선택 | **68개 네이티브 모디파이어** + 궤적 파이프라인 |
| 하이드레이트 | — | **F3/F4, 수소결합, 케이지(5¹²/5¹²6²/5¹²6⁴), GRADE, 점유율** |

## 기능

- **헤드리스 인프로세스 OVITO** — `import ovito`, GUI나 소켓 없이 어디서나 실행.
- **GROMACS & LAMMPS 네이티브** — `.gro`, `.xtc`/`.trr`, LAMMPS 덤프/데이터, XYZ, CIF, NetCDF.
- **68개 분석 모디파이어** — RDF, coordination, CNA/PTM/IdentifyDiamond(얼음 Ih/Ic), 클러스터, 표현식 선택.
- **실사 렌더링** — **OSPRay** 레이트레이싱(앰비언트 오클루전 + 디노이징)을 **직교(ortho) 투영**과 어두운
  배경에 기본 적용해 PNG를 채팅에 바로 반환합니다(Tachyon·OpenGL도 선택 가능).
- **케이지 시각화** — `render_cages`는 각 케이지를 **종류별 색으로 칠한 와이어프레임 다면체**로 그립니다.
  구성 O 정점과 그 사이의 수소결합 선(엣지)이 같은 색(5¹² 청록, 5¹²6⁴ 빨강)을 공유하고 선 두께도 정점에
  맞춰, 노란 박스 안에서 ClavisCage 뷰어 느낌을 살립니다.
- **클라스레이트 하이드레이트 스위트** — F3/F4 질서 변수, 수소결합 네트워크, 케이지 식별 및 구조 분류
  (sI/sII/sH), 케이지 점유율까지. 검증된 ClavisCage 엔진을 재사용합니다.
- **컨텍스트 절약** — 모든 도구는 요약, 표, 개수, 이미지만 반환하며 **원자 배열 원본은 반환하지 않음**.

## 빠른 시작

```bash
git clone https://github.com/wjgoarxiv/ovito-mcp.git
cd ovito-mcp
uv venv && uv pip install -e ".[dev]"
uv run pytest -q
```

Claude Desktop 설정(`claude_desktop_config.json`):
```json
{ "mcpServers": { "ovito": { "command": "uvx", "args": ["ovito-mcp"],
  "env": { "OVITO_DATA_ROOT": "/데이터/경로" } } } }
```

그런 다음 이렇게 요청해 보세요:
```
/data/sII_hydrate.gro 를 열어줘. 어떤 하이드레이트 구조이고 케이지 종류별 개수는? coordination으로 색칠해서 렌더해줘.
```

전체 도구 목록은 [docs/TOOLS.md](./docs/TOOLS.md), 상세 설명은 [영문 README](./README.md)를 참고하세요.

## 라이선스

[MIT](./LICENSE).
