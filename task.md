# task.md

작업하면서 적는 진행 기록. 끝난 건 [x], 겪은 실패는 아래 "겪은 문제"에 그때그때 적는다.

## 0. 준비
- [x] PDF 25쪽 전부 읽음
- [x] 예제 4개 examples/ 로 복사 (zip 원본과 md5 같음)
- [x] 예제 4개 전부 읽고 쓰이는 명령·지시어·문법 집계 -> docs/범위.md
- [x] 프롬프트 원문 -> docs/prompts.md
- [ ] llvm 설치 (brew install llvm, llvm-mc 용)

## 1. 구현 (rvasm.py)
- [x] 줄 스캐너: 주석/쉼표/라벨 콜론을 따옴표 인식하며 처리, CRLF·BOM
- [x] 수식 계산기 (숫자, 문자 상수, 심볼, 연산자)
- [x] Pass 1: 영역별 위치 카운터, 라벨 (영역, 오프셋), .equ, li 크기 결정
- [x] 배치: text base, _data_start, _bss_start, _bss_end, 미리 정의 심볼 5개
- [x] Pass 2: 실제 명령 56개 인코딩, 가상 명령 확장, 범위 검사
- [x] 지시어 11개
- [x] 오류 모아서 전부 출력, 종료 코드 1, .bin 삭제
- [x] .bin / .lst 출력

## 2. 테스트 (tests/)
- [ ] PDF 골든값
- [ ] 인코딩 경계값
- [ ] li / la
- [ ] 배치·지시어
- [ ] 파싱
- [ ] 오류
- [ ] llvm-mc 대조 (명령 56개)
- [ ] examples 4개 + PDF 예제 어셈블

## 3. 문서
- [ ] README.md
- [ ] docs/동작.md
- [ ] docs/검증.md

## 4. 독립 검증 (검증 프롬프트)
- [ ] 무작위 1000개 이상 llvm-mc 대조
- [ ] 보고된 실패 수정

## 5. CPUlator 확인
- [ ] raw 로드 방법 확인
- [ ] PDF 스위치->LED 예제 Disassembly 비교, 실행
- [ ] 예제 4개 실행

## 겪은 문제

(입력 / 기대 / 실제 / 고친 방법 순으로 적는다)
