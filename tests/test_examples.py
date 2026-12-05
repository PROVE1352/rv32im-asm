"""examples/ 의 예제 4개와 PDF 예제가 어셈블되는지."""

import pathlib

import pytest

import rvasm
from helpers import ROOT, BASE, sym

EXAMPLES = sorted((ROOT / 'examples').glob('*.s'))
HERE = pathlib.Path(__file__).resolve().parent


def test_four_examples_exist():
    assert [p.name for p in EXAMPLES] == ['asm_example1.s', 'asm_example2.s',
                                          'asm_example3.s', 'asm_example4.s']


@pytest.mark.parametrize('path', EXAMPLES, ids=[p.name for p in EXAMPLES])
def test_example_assembles(path):
    text = path.read_bytes().decode('utf-8-sig')
    r = rvasm.assemble(text, str(path))
    assert r.errors == []
    assert r.warnings == []
    assert r.data_start % 16 == 0
    assert r.data_start >= BASE + r.text_size
    # .bin 크기 = data 끝 - 0x10000 (bss 는 포함하지 않는다)
    assert len(r.bin) == r.data_end - BASE
    assert r.data_size > 0
    assert sym(r, '_start') == BASE
    assert r.symbols['_start'].glob


@pytest.mark.parametrize('path', EXAMPLES, ids=[p.name for p in EXAMPLES])
def test_example_lst_symbols_match_bin(path):
    # .lst 심볼 주소의 바이트와 .bin 의 같은 위치가 일치하는지 (data 라벨 몇 개)
    r = rvasm.assemble(path.read_bytes().decode('utf-8-sig'), str(path))
    for s in r.symbols.values():
        if s.kind == 'label' and s.section == 'data':
            for it in r.items:
                if it.addr == s.value and it.data:
                    off = s.value - BASE
                    assert r.bin[off:off + len(it.data)] == it.data
                    break


def test_pdf_switch_led_example():
    r = rvasm.assemble((HERE / 'pdf_switch_led.s').read_text(encoding='utf-8'), 'p21.s')
    assert r.errors == []
    w = r.words(BASE, r.text_size // 4)
    assert w[:2] == [0x00040137, 0x00010113]                  # li sp, _stack_top
    assert w[2:4] == [0xFF200437, 0x04040413]                 # li s0, SW (lo=0x40)
    assert w[4:6] == [0xFF2004B7, 0x00048493]                 # li s1, LEDR (lo==0 도 addi)
    assert sym(r, 'main') == 0x10020
    assert sym(r, 'show') == 0x10038
    assert sym(r, 'count') == 0x10040
    assert r.word_at(0x10024) == 0x014000EF                   # call show (+0x14)
    assert r.word_at(0x10034) == 0xFEDFF06F                   # j main (-0x14)
    assert len(r.bin) == 0x44


def test_pdf_directive2_example():
    r = rvasm.assemble((HERE / 'pdf_directive2.s').read_text(encoding='utf-8'), 'p15.s')
    assert r.errors == []
    assert sym(r, 'loop') == 0x10010
    assert len(r.bin) == r.text_size == 0x1C                  # data 가 없으면 text 끝에서 끝


def test_examples_cli(tmp_path):
    # 실제 CLI 로도 돌려서 .bin 크기 확인 (examples 폴더는 건드리지 않게 복사본으로)
    for p in EXAMPLES:
        q = tmp_path / p.name
        q.write_bytes(p.read_bytes())
        assert rvasm.main([str(q)]) == 0
        r = rvasm.assemble(p.read_bytes().decode('utf-8-sig'), str(p))
        assert (tmp_path / p.name.replace('.s', '.bin')).stat().st_size == r.data_end - BASE
