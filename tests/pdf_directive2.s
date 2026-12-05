# PDF 15쪽 지시어② 예제
        .equ  LEDR,   0xFF200000
        .equ  SW,     0xFF200040
        .globl _start
        .text
_start: li    t0, SW
        li    t1, LEDR
loop:   lw    t2, 0(t0)       # 스위치 읽기
        sw    t2, 0(t1)       # LED 에 출력
        j     loop
