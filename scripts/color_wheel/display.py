"""Reuse the Olympus Color/Vivid sign and 13x22 digit bitmaps on E125."""
from wheel import *

# Bitmap data addresses in stock OSD bank 1, in numeric order. Same type/size.
DIGITS=[0xa2cad9b4,0xa2cad02c,0xa2cad128,0xa2cad224,0xa2cad330,0xa2cad430]
def draw(alloc,emit,hook,w):
 def data(x):
  p=alloc(len(x));w(p,x);return p
 def rect(c):
  c.h('9c');c.callto(0xd57d11,0xf0,0x5c)
 # OEM PM21 understands -4..+3. Use the native table for the sign and
 # first four magnitudes. Render +/-4 and +/-5 via their original OSD records.
 def value(c):
  c.addr('fc a9',ACTIVE);c.h('a5 01');c.branch('c9','orig')
  c.addr('fc ad',PANEL);c.h('fa c9 81 00');c.branch('c9','orig')
  c.addr('fc a9',CUR);c.h('a5 0c');c.branch('c6','orig')
  c.addr('fc dc',ROW);c.h('f4 04 10 a0 03');c.branch('c3','neg')
  c.h('80 03');c.branch('ca','orig')
  c.label('neg');c.h('a0 fc');c.branch('c2','orig');c.h('80 fc')
  c.label('orig');c.h('83 f1 5e f1 e8');c.go(0xe3338f);return c
 hook(0xe3338a,'83 f1 5e f1 e8',emit(value))
 def magnitude(c):
  # D0=saved x, D1=y. Replace A1 only in the last digit cell.
  c.h('f8 fe f8 43 00 42 04')
  c.addr('fc a8',CUR);c.h('a0 0c');c.branch('c6','back')
  c.addr('fc dc',ROW);c.h('f4 00 10 a0 04');c.branch('c8','four')
  c.h('a0 fb');c.branch('c8','five');c.h('a0 05');c.branch('c9','back')
  c.label('five');c.addr('fc dd',DIGITS[5]-B);c.branch('ca','back')
  c.label('four');c.addr('fc dd',DIGITS[4]-B)
  c.label('back');c.h('5c 00 58 04 f8 fe 08');c.go(passthrough);return c
 def original(c):
  c.callto(0xd5807a,0xf0,0x60);c.go(0xd5739b);return c
 passthrough=emit(original)
 suffix=emit(magnitude)
 # Palette samples taken from E125 LCD layer 1. Approximate hue markers.
 # Keep only the native Color/Vivid labels, swatch and the signed value.
 colors=[1,79,13,81,105,62,52,58,90,8,7,60]
 palette=data(bytes(colors))
 def paint(c):
  c.h('fa c0 b0 fd 42 18 93');c.addr('fc ab',CUR);c.h('af 0c');c.branch('c4','valid');c.h('0c')
  c.label('valid')
  c.h('80 01 42 0c 80 1a 42 04');c.addr('fc dc',palette)
  c.h('f4 0c 42 08 95 1a 2c 50 02 59 18 e4 2d 56 00')
  rect(c)
  c.h('00 df f0 40');return c
 panel=emit(paint)
 def bridge(c):
  c.h('fa c8 fc 01');c.branch('c4','stock')
  c.h('f8 fe fc 42 00');c.addr('fc ac',PANEL);c.h('fa c8 81 00');c.branch('c9','exit')
  c.addr('fc a8',ACTIVE);c.h('a0 01');c.branch('c9','exit')
  c.h('fa c9 72 01');c.branch('c9','chip')
  c.h('58 00 fa c8 59 02');c.branch('c8','digit')
  c.h('fa c8 09 02');c.branch('c9','exit')
  c.label('digit');c.h('f8 fe 04');c.go(suffix)
  c.label('chip');c.h('a5 56');c.branch('c9','exit')
  c.h('58 00 fa c8 50 02');c.branch('c8','paint');c.h('fa c8 00 02');c.branch('c9','exit')
  c.label('paint');c.h('f8 fe 04');c.callto(panel,0xf0,0x40);c.go(0xd5739b)
  c.label('exit');c.h('58 00 f8 fe 04')
  c.label('stock');c.go(passthrough);return c
 hook(0xd57396,'cd e4 0c f0 60',emit(bridge))
