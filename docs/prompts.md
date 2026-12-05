# 사용한 프롬프트

Claude Code 에 넣은 프롬프트 원문이다. 세 개를 한 번에 넣었고 순서대로 생성, 검증, CPUlator 확인용이다.
고치지 않고 그대로 옮겼다.

## 1. 생성 프롬프트

```
RV32IM 어셈블러를 Python 3로 만든다. 저장소는 ~/rv32im-asm (없으면 만들고 git init).

명세는 /Users/kyuchan/Downloads/RV32IM_어셈블러_과제.pdf 를 처음부터 끝까지 직접 읽고 따른다.
요약에 의존하지 말고 PDF의 표(명령 56개, 가상 명령, 지시어 11개, 인코딩 예시값)를 기준으로 삼는다.
각 작업은 task.md 를 작성하면서 진행한다.

[가장 중요한 조건]
AI를 사용한 제출이므로 examples/ 안의 예제 4개(스톱워치, 반응속도, 공 튀기기, 명령 해석기)가
전부 오류 없이 어셈블되어야 한다. PDF에서 "지원하지 않아도 됨"이라고 한 것
(수식 label+4, %hi/%lo, 지역 라벨 1: 1b 1f, /* */ 주석 등)이라도 예제에 나오면 구현한다.
가장 먼저 examples/*.s 를 전부 읽고, 쓰이는 명령·지시어·문법을 목록으로 뽑아
PDF 범위 밖인 것을 docs/범위.md 에 적은 뒤 구현을 시작한다.

[인터페이스]
python3 rvasm.py prog.s  ->  prog.bin (raw 바이트), prog.lst
오류가 하나라도 있으면 "파일:줄: 메시지"를 첫 오류에서 멈추지 말고 전부 출력하고 종료 코드 1.
이때 .bin 은 만들지 않고, 이전 실행에서 남은 같은 이름의 .bin 도 지운다.

[PDF 안에서 서로 어긋나는 곳. 아래처럼 이미 정했다. docs/동작.md 에 근거와 함께 적는다]
- 가상 명령 표의 "jal label -> jal a0, label" 은 오타로 보고 표준대로 jal ra, label 로 한다.
- 지시어①은 ".bss 는 .space 만 허용"이지만 지시어④ 예제가 .bss 안에서 .align 4 를 쓴다.
  .bss 에서는 .space 와 .align 둘 다 허용하고, 그 밖의 값 지시어는 오류.
- 지시어③은 ".half 주소가 2의 배수가 아니면 경고 또는 오류"지만 같은 장 예제가 .half 를 0x10043 에 둔다.
  경고만 내고 그 자리에 그대로 기록한다(자동 정렬 안 함). .word 도 자동 정렬 안 함.
- .data 가 비어 있으면 .bin 은 text 끝에서 끝난다(뒤 패딩 없음). data 가 있으면 파일 끝 = data 끝.

[PDF에 정답이 있는 값. 전부 pytest 골든 테스트로 고정]
- sw t0, 8(sp) = 0x00512423 / beq a0, a1, +8 = 0x00B50463
- nop 0x00000013, ecall 0x00000073, ebreak 0x00100073, fence 0x0FF0000F, mret 0x30200073, wfi 0x10500073, ret 0x00008067
- li t0, 0x12345FFF -> lui t0,0x12346 ; addi t0,t0,-1
- la: PC=0x10008, 심볼=0x10400 -> auipc t0,0 ; addi t0,t0,0x3F8
- PDF 출력 형식 장의 .lst 예시 소스를 그대로 어셈블했을 때 기계어 11개가
  00040137 00010113 FF2002B7 00028293 00000317 02030313 00032383 00138393 00732023 0072A023 FF1FF06F
  이고, 0x1002C 는 0 패딩, count = 0x00010030, 심볼 테이블이 _start 00010000 T G / loop 00010018 T /
  count 00010030 D / LEDR FF200000 = 과 일치.
- 지시어③ 예제(_data_start=0x10030 가정): ntask 0x1003C, flags 0x10040, period 0x10043, name 0x10047,
  바이트가 03 00 00 00 / 01 00 01 / 64 00 FA 00 / 72 74 6F 73 00.

[인코딩. 하나씩 테스트로 고정]
- Python 정수는 비트 폭이 없다. 필드마다 마스크하고 최종값은 & 0xFFFFFFFF 후 struct.pack('<I').
- B: offset = 라벨 - 이 명령의 PC. 범위 -4096..4094, 짝수. 4096, 4095, -4098 은 오류.
- J: 범위 -1048576..1048574, 짝수.
- 12비트 즉시값은 andi/ori/xori/sltiu 포함 전부 부호 있는 -2048..2047. andi t0,t0,0xFFF 는 오류.
- slli/srli/srai shamt 0..31, 32 는 오류. srai 는 imm[11:5]=0100000.
- lui/auipc imm20 은 0..0xFFFFF.
- CSR 번호 0..0xFFF, uimm5 0..31. CSR 이름 9개(mstatus 0x300 ... mhartid 0xF14)는 번호로 바꾸고 그 외는 숫자로 받는다.
- fence 는 인자 없는 형태만.

[가상 명령 li / la]
- li 값은 먼저 부호 있는 32비트로 바꾼 뒤 판단한다. 32비트를 벗어나면 오류.
  li 0xFFFFFFFF -> addi rd,x0,-1 (1개), li 0xFFFFF800 -> addi rd,x0,-2048 (1개).
  이걸 안 하면 hi 가 20비트를 넘어 깨진다.
- -2048..2047 이면 addi 1개, 아니면 항상 lui+addi 2개(lo==0 이어도 생략 금지).
  hi=(imm+0x800)>>12 (& 0xFFFFF), lo=imm-(hi<<12).
  경계 고정: 0x7FF 1개 / 0x800 hi=1 lo=-2048 / 0xFFF hi=1 lo=-1 / 0x7FFFF800 hi=0x80000 / 음수 li.
- Pass 1 에서 크기가 정해져야 하므로 li 피연산자가 라벨·아직 정의 안 된 심볼이면 8바이트로 잡는다.
  Pass 1 과 Pass 2 의 명령 크기가 다르면 내부 오류로 멈추는 assert 를 둔다.
- la: 항상 8바이트, auipc 의 PC 기준 delta 로 hi/lo 계산. 앞쪽 라벨(음수 delta)과 뒤쪽 라벨 둘 다 테스트.
- call 은 PDF 대로 jal ra 1개(GNU as 는 auipc+jalr 2개로 푼다는 점을 docs 에 적는다).
- bgt/ble/bgtu/bleu 는 피연산자 순서를 바꾼다. csrr/csrw/csrsi/csrci 는 PDF 표대로.

[배치와 지시어]
- 영역마다 위치 카운터를 따로 두고, 라벨은 (영역, 오프셋)으로 기록했다가 Pass 1 이 끝난 뒤
  영역 base 를 더해 절대주소로 확정한다. text 전체 크기를 알아야 data 주소가 나오기 때문.
  .text -> .data -> .bss -> .text 로 다시 돌아오는 PDF 예제와, .data 가 .text 보다 먼저 나오는 소스를 둘 다 테스트.
- .text 0x00010000, _data_start = text 끝을 16바이트로 올림, _bss_start = data 끝을 16바이트로 올림,
  _bss_end = bss 끝, _stack_top = 0x00040000, TEXT_START = 0x00010000. 이 5개는 미리 정의 심볼로
  li/la/.word 피연산자에 쓸 수 있어야 한다.
- .bin = text ‖ 0패딩 ‖ data, 파일 오프셋 = 주소 - 0x00010000, bss 는 파일에 없음.
- .word 라벨: 크기는 Pass 1 에서 4, 값은 Pass 2 에서 채운다(점프 테이블).
- .byte -128..255, .half -32768..65535, 리틀엔디안. 범위 밖은 오류.
- .align k 패딩 = (2^k - pc % 2^k) % 2^k, 0 으로 채움.
- .equ 재정의는 오류. 즉시값 자리와 imm(rs1) 의 imm 자리 둘 다 쓸 수 있다. .lst 에 = 로 표시.
- .globl / .global 은 라벨보다 먼저 나와도 G 표시. 첫 줄에 영역 지시어가 없으면 .text.

[파싱]
- 주석 제거와 쉼표 분리를 단순 split 으로 하지 않는다. .asciz "a#b, c", li a0, '#', li a0, ',' 가 깨지면 안 된다.
- 문자열 이스케이프 \n \t \0 \\ \" 처리. .ascii 는 끝 0 없음, .asciz 는 붙임.
- 숫자: 10진, 0x, 0b, 음수(-0x10 포함), 문자 상수 'A'.
- 라벨: 영문자·숫자·_·. 로 구성, 숫자로 시작 불가, 대소문자 구분. 라벨만 있는 줄, 한 주소에 라벨 여러 개.
- lw t0, (a0) 은 imm 0. 0( sp ) 처럼 공백이 섞여도 받는다.
- 레지스터 x0~x31 + ABI 이름, fp = s0. x32 는 오류.
- 입력 파일의 CRLF 줄바꿈, UTF-8 BOM, 한글 주석을 처리한다.

[오류. 전부 테스트로 고정]
미정의/중복 라벨, 즉시값 범위 초과, 분기 거리 초과/홀수, 잘못된 레지스터, 피연산자 개수,
알 수 없는 명령/지시어(fadd.s, .section 등), .bss 안의 값 지시어. 각각 .bin 이 생기지 않는지도 본다.

[.lst]
각 줄: 주소, 기계어(16진 8자리), 원본 소스. 가상 명령은 확장된 명령을 모두 보여 준다.
끝에 심볼 테이블: 이름, 주소, 영역(T/D/B), G 표시, .equ 는 =.

[검증 수단. 이걸 통과해야 완료]
1. 위의 골든 테스트와 경계값 테스트가 전부 pytest 로 있다.
2. llvm-mc 가 있으면(없으면 brew install llvm)
   llvm-mc --triple=riscv32 -mattr=+m,+zicsr -show-encoding 으로
   실제 명령 56개 각각을 경계 즉시값 포함해 인코딩 비교하는 테스트를 만든다.
   가상 명령은 GNU 와 확장이 다를 수 있으므로 llvm-mc 비교 대상에서 빼고 PDF 규칙으로 검사한다.
3. examples/*.s 4개와 PDF 예제가 전부 어셈블된다.
완료 조건 명령: cd ~/rv32im-asm && python3 -m pytest -q && for f in examples/*.s; do python3 rvasm.py "$f" || exit 1; done

[문서] 한국어, 2019~2022년쯤 학생이 쓴 README 말투. 정돈된 AI식 나열과 장식은 피한다.
- README.md: 무엇이 어디 있는지, 사용법
- docs/범위.md: 예제에서 뽑은 PDF 범위 밖 문법과 처리 방법
- docs/동작.md: 2-pass 구조, 인코딩, li/la 보정, 배치 규칙, 위의 "어긋나는 곳" 결정과 근거
- docs/검증.md: 무엇을 어떻게 검증했고, 어디서 틀렸고, 어떻게 고쳤는지 (실제로 겪은 것만)
- docs/prompts.md: 이 프롬프트와 검증·CPUlator 프롬프트 원문

[git] 단계마다 커밋한다.
```

## 2. 검증 프롬프트

```
~/rv32im-asm 의 RV32IM 어셈블러를 독립적으로 검증한다. 명세는
/Users/kyuchan/Downloads/RV32IM_어셈블러_과제.pdf. 저장소의 docs/검증.md 와 기존 테스트 결과는
믿지 말고 직접 확인한다. 어셈블러 코드는 고치지 말고, 재현 가능한 실패만 보고한다.
새 테스트는 tests/verify_*.py 로 추가해도 된다.

이미 정해진 결정(이걸 기준으로 판정): jal label = jal ra / .bss 에서 .space·.align 허용 /
홀수 주소 .half 는 경고만 / data 가 비면 .bin 은 text 끝에서 끝 / call 은 jal ra 1개 /
li 는 부호 있는 32비트로 바꾼 뒤 12비트면 1개, 아니면 lo==0 이어도 lui+addi 2개.

확인할 것:
1. 무작위 대조: 포맷별(R/I/S/B/U/J/CSR)로 레지스터·즉시값을 무작위 생성해 1000개 이상 만들고
   llvm-mc --triple=riscv32 -mattr=+m,+zicsr -show-encoding 결과와 한 개씩 비교한다.
   경계값(-2048, 2047, shamt 0/31, 분기 ±4094/±4096, jal ±1MiB 근처) 반드시 포함.
2. PDF 골든값: sw t0,8(sp)=0x00512423, beq a0,a1,+8=0x00B50463, 고정 인코딩 7개
   (nop ecall ebreak fence mret wfi ret), PDF .lst 예시 11개 기계어와 심볼 테이블,
   지시어③ 예제의 주소와 바이트.
3. 오류가 나야 하는 입력: addi t0,t0,5000 / andi t0,t0,0xFFF / lw t0,4096(sp) / slli t0,t0,32 /
   홀수·범위 밖 분기 / x32 / add t0,t1 / 미정의·중복 라벨 / .equ 재정의 / fadd.s / .section /
   .bss 안 .word. 각각 오류가 나고 .bin 이 생성되지 않는지, 이전 .bin 이 남아 있지 않은지 본다.
4. 가상 명령: li 0x7FF / 0x800 / 0xFFF / 0x7FFFF800 / 0xFFFFF800 / 0xFFFFFFFF / 음수 / lo==0 인 값,
   라벨을 쓴 li 가 8바이트인지, la 의 PC 기준(앞·뒤 라벨 둘 다), bgt/ble/bgtu/bleu 피연산자 교환,
   csrr/csrw/csrsi/csrci.
5. 배치: .text -> .data -> .bss -> .text 순서 소스와 .data 가 먼저 나오는 소스에서 라벨 주소,
   examples/*.s 각각의 .bin 크기 = (data 끝 - 0x10000), data 시작 16바이트 정렬,
   .lst 심볼 주소와 실제 바이트 위치 일치, bss 가 파일에 없음.
6. 파싱: .asciz "a#b, c", li a0,'#', li a0,',', 이스케이프 5종, CRLF·BOM 이 든 파일, lw t0,(a0).
7. .bin 을 llvm-objcopy -I binary -O elf32-littleriscv 등으로 감싼 뒤 llvm-objdump -d 로 역어셈블해
   .lst 의 텍스트 영역과 명령 단위로 일치하는지 본다.

보고 형식: 실패마다 (입력 한 줄, 기대값, 실제값, 근거가 된 PDF 쪽 또는 llvm-mc 출력).
마지막에 완료 조건 명령을 직접 돌린 출력 그대로:
cd ~/rv32im-asm && python3 -m pytest -q
```

## 3. CPUlator 확인 프롬프트

```
Claude in Chrome 으로 https://cpulator.01xz.net/?sys=rv32-de10-lite 에서
~/rv32im-asm 어셈블러 출력이 실제로 도는지 확인한다. 새 탭에서 작업한다.

1. 먼저 CPUlator 에 raw 바이너리를 0x00010000 에 올리는 방법을 찾는다(File 메뉴, 메모리 창 등).
   방법을 찾지 못하면 우회책을 임의로 쓰지 말고, 찾아본 메뉴와 가능한 대안을 정리해 멈추고 보고한다.
2. PDF의 스위치->LED 예제: 같은 소스를 CPUlator 편집기에서 Compile and Load 하고
   Disassembly 창과 내 prog.lst 를 "명령 단위 의미"로 비교한다. 주소로 줄을 맞추지 않는다.
   CPUlator 는 GNU as 라서 lo==0 인 li(예: li t0, LEDR)를 lui 1개로, call 을 auipc+jalr 2개로 풀기 때문에
   그 지점부터 주소가 밀린다. 이런 가상 명령 확장 차이는 "예상된 차이"로 따로 표시하고,
   실제 명령(add, lw, beq 등)의 인코딩이 다른 경우만 불일치로 보고한다.
3. 내 .bin 을 0x00010000 에 로드하고 PC=0x00010000 으로 두고 실행한다.
   SW 를 바꿔 LEDR 이 따라가는지 확인한다.
4. examples 4개 각각 같은 방식으로 로드·실행하고 요구 동작을 확인한다:
   스톱워치(HEX 분:초:1/100, KEY0 시작/정지, KEY1 리셋), 반응속도(LEDR9, ms 표시, FAIL),
   공 튀기기(VGA 이동, SW 속도, KEY 색, 튕긴 횟수), 명령 해석기(JTAG UART 로 HELP/LED/HEX/SW/TIMER).
   wfi 는 CPUlator 에서 nop 처럼 동작하므로 멈춰 기다리는 동작을 기대하지 않는다.
5. 브라우저 alert/confirm 을 띄우는 버튼은 누르지 않는다. 같은 동작이 2~3번 실패하면 멈추고 보고한다.
6. 예제별로 gif_creator 로 녹화한다(파일명 예: cpulator_stopwatch.gif). 제출용 영상은 사람이 따로 찍는다.

보고: 예제별 통과/실패, 실패 시 PC·레지스터·Disassembly 화면 근거, 실제 명령 인코딩이 다른 줄.
어셈블러 코드는 고치지 않는다.
```
