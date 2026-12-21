"""BookTr desktop artwork, drawn at high resolution for Windows display scaling."""
from functools import lru_cache
from math import sin, cos, pi

from PIL import Image, ImageDraw

INK = '#103f43'
TEAL = '#08766f'
GOLD = '#ffb657'


def curve(a, b, c):
    return [tuple((1-t)**2*x + 2*t*(1-t)*y + t*t*z for x,y,z in zip(a,b,c))
            for t in (i/32 for i in range(33))]


@lru_cache(maxsize=8)
def artwork(name):
    logo = name == 'logo'
    size = 128 if logo else 300
    im = Image.new('RGBA', (size*4, 512))
    d = ImageDraw.Draw(im)

    def xy(points):
        return [(round(x*4),round(y*4)) for x,y in points]

    def box(b):
        return tuple(round(x*4) for x in b)

    def poly(pts, col):
        d.polygon(xy(pts), fill=col)

    def line(pts, col, width=2):
        d.line(xy(pts), fill=col, width=round(width*4), joint='curve')

    def star(x,y,r,col):
        poly([(x+cos(i*pi/4)*r*(.32 if i%2 else 1),
               y+sin(i*pi/4)*r*(.32 if i%2 else 1)) for i in range(8)],col)

    if logo:
        d.rounded_rectangle(box((1,1,127,127)),radius=114,fill=INK)
        for side in (-1,1):
            x = 64 + side*49
            poly([(64,55),(x,40),(x,94),(64,106)],'#57c7ac')
            x = 64 + side*42
            poly(curve((64,45),(x-side*12,24),(x,29)) +
                 curve((x,83),(x-side*12,79),(64,98)), '#fff9e9' if side<0 else '#beede0')
        line([(64,45),(64,100)],INK,3)
        poly([(80,34),(92,30),(92,65),(86,61),(80,68)],GOLD)
        star(54,24,10,GOLD)
        return im

    reading = name == 'read'
    d.ellipse(box((70,4,230,124)),fill='#def1e9' if reading else '#fce8d6')
    d.ellipse(box((69,107,231,120)),fill='#bbdbce' if reading else '#eac9af')
    for x,y,r in [(62,43,8),(94,14,4),(218,23,7),(241,87,5)]:
        star(x,y,r,'#d68a36' if x<150 else TEAL)
    if reading:
        for side in (-1,1):
            def points(seq):
                return [(150+side*x,y) for x,y in seq]
            poly(points([(0,62),(78,45),(90,101),(0,114)]),INK)
            for inset,drop,fill in [(7,14,TEAL),(4,9,'#b3dacc'),(0,0,'#fffdf4')]:
                top = curve((0,43+drop),(31,20+drop),(65+inset,30+drop))
                bottom = curve((78+inset,88+drop),(35,80+drop),(0,103+drop))
                poly(points(top+bottom),fill)
                line(points(top+bottom),INK,1.8)
            for n in range(5):
                y=54+n*8
                line(points(curve((10,y),(30,y-12),(55+n*2,y-9))), '#85a99f',1.7)
        poly([(185,28),(197,28),(205,73),(197,68),(192,76)],'#ef9042')
        line([(150,43),(150,104)],INK,2)
    else:
        for i in range(9):
            x=150+(i-4)*6
            h=[4,9,14,7,21,11,16,8,4][i]
            d.rounded_rectangle(box((x-1.8,73-h,x+1.8,73+h)),7,fill='#d77735')
        arch=[(150+53*cos(t*pi/80),72-53*sin(t*pi/80)) for t in range(81)]
        line(arch,INK,14)
        line([(x,y-2) for x,y in arch],TEAL,6)
        for sign in (-1,1):
            def cup(x,w,top,bot,col):
                cx=150+sign*x
                d.rounded_rectangle(box((cx-w/2,top,cx+w/2,bot)),round(w*1.85),fill=col)
            cup(54,26,61,103,INK)
            cup(58,14,66,97,TEAL)
            cup(42,19,55,111,INK)
            cup(41,12,59,107,'#41ab97')
            cup(39,4,65,101,'#98e1cd')
    return im

