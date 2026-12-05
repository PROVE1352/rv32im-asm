# rv32im-asm

RV32IM 어셈블러 과제다. 어셈블리 소스(.s)를 읽어서 CPUlator rv32-de10-lite 의 0x00010000 에
그대로 올려 실행할 수 있는 raw 바이너리(.bin)와 확인용 리스팅(.lst)을 만든다.
Python 3 파일 하나(rvasm.py)이고 표준 라이브러리만 쓴다.

Claude Code 를 써서 만들었다. 넣은 프롬프트 원문은 docs/prompts.md 에 있다.

## 사용법

    python3 rvasm.py prog.s

같은 폴더에 prog.bin 과 prog.lst 가 생긴다. prog.bin 은 text 뒤에 16바이트 정렬 패딩, 그 뒤에 data 를
이어 붙인 것이라 파일 오프셋이 곧 (주소 - 0x00010000) 이다. bss 는 파일에 들어가지 않는다.

오류가 있으면 첫 오류에서 멈추지 않고 전부 `파일:줄: 메시지` 형식으로 stderr 에 찍고 종료 코드 1 로 끝난다.
이때 .bin 은 만들지 않고, 전에 만들어 둔 같은 이름의 .bin(과 .lst)도 지운다. 그래서 오류가 난 채로
옛날 .bin 을 CPUlator 에 올리는 일은 없다.

    $ python3 rvasm.py bad.s
    bad.s:3: 즉시값 범위(-2048..2047)를 벗어났다: 5000
    bad.s:6: 오프셋 범위(-2048..2047)를 벗어났다: BIG = 4096
    bad.s:7: 정의되지 않은 심볼: nowhere

홀수 주소에 놓인 .half 처럼 경고만 하는 경우는 `파일:줄: 경고: ...` 로 찍고 정상 종료(0)한다.

다른 파이썬 코드에서 부를 수도 있다. 테스트는 전부 이 방식으로 돈다.

    import rvasm
    r = rvasm.assemble(open('prog.s').read(), 'prog.s')
    r.errors      # ['prog.s:3: ...', ...]  비어 있으면 성공
    r.bin         # bytes (오류가 있으면 None)
    r.lst         # 리스팅 문자열
    r.symbols     # 이름 -> Symbol (value, flag 가 T/D/B/=, glob)

## 파일

    rvasm.py              어셈블러 전부
    examples/             과제에서 받은 예제 4개 (스톱워치, 반응 속도, 공 튀기기, 명령 해석기). 원본 그대로
    tests/                pytest 테스트, PDF 예제 소스 2개(pdf_switch_led.s, pdf_directive2.s)
    tests/verify_*.py     따로 시킨 독립 검증 테스트. python3 -m pytest -q tests/verify_*.py 로 돌린다
    docs/범위.md           예제에 나오는데 PDF 범위 밖인 문법과 처리 방법
    docs/동작.md           2-pass 구조, 인코딩, li/la, 배치 규칙, PDF 에서 애매했던 곳을 어떻게 정했는지
    docs/검증.md           무엇을 어떻게 확인했고 어디서 틀렸는지
    docs/prompts.md       사용한 프롬프트 원문
    task.md               작업하면서 쓴 체크리스트와 겪은 문제 기록

## 지원하는 것

PDF 표에 있는 실제 명령 56개(RV32I 40, M 8, Zicsr 6, mret, wfi), 가상 명령 20개,
지시어 11개(.text .data .bss .globl/.global .equ .byte .half .word .ascii .asciz .space .align)를 다 넣었다.
여기에 예제 4개를 돌리려고 PDF 범위 밖의 것도 몇 가지 넣었는데(상수 수식, csrs/csrc, bgtz/bltz/blez/bgez,
\r \b \' 이스케이프 등) 자세한 건 docs/범위.md 에 적었다.

메모리 배치는 PDF 대로 고정이다. text 는 0x00010000 에서 시작하고, data 는 text 끝을 16바이트로 올린 곳,
bss 는 data 끝을 16바이트로 올린 곳에서 시작한다. TEXT_START, _data_start, _bss_start, _bss_end,
_stack_top(0x00040000) 다섯 개는 미리 정의돼 있어서 소스에서 라벨처럼 쓸 수 있다.

## 테스트

    python3 -m pytest -q

llvm-mc 대조 테스트(tests/test_llvm_mc.py)는 llvm-mc 가 PATH 나 /opt/homebrew/opt/llvm/bin 에 있어야 돈다.
없으면 그 파일만 skip 된다. 맥이면 `brew install llvm` 으로 깔 수 있다(keg-only 라 PATH 에는 안 들어간다).

예제 4개를 한 번에 어셈블해 보려면

    for f in examples/*.s; do python3 rvasm.py "$f" || exit 1; done
