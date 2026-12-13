"""Layer construction on integer, fully supported horizontal rectangles."""

from collections import defaultdict
from collections.abc import Iterator
from math import isqrt
from time import monotonic

from alds.domain.packing3d.geometry import Row, Size, fits, oriented

Rect = tuple[int, int, int, int]  # left, bottom, right, top
ROTATIONS = ("XYZ", "YXZ", "XZY", "ZXY", "YZX", "ZYX")


def subtract(free: list[Rect], used: Rect) -> list[Rect]:
    """MaxRects split followed by removal of contained free rectangles."""
    x,y,r,t=used
    parts=set()
    for a,b,c,d in free:
        if a>=r or b>=t or c<=x or d<=y:
            parts.add((a,b,c,d))
            continue
        if a<x: parts.add((a,b,x,d))
        if b<y: parts.add((a,b,c,y))
        if c>r: parts.add((r,b,c,d))
        if d>t: parts.add((a,t,c,d))
    return sorted(p for p in parts if not any(
        q!=p and q[0]<=p[0] and q[1]<=p[1] and q[2]>=p[2] and q[3]>=p[3] for q in parts))


def _merge(rects: list[Rect]) -> list[Rect]:
    """Adjacent blocks at equal height can support the next block together."""
    rects=sorted(rects)
    for i,(a,b,c,d) in enumerate(rects):
        for j in range(i+1,len(rects)):
            x,y,r,t=rects[j]
            if (a==x and c==r and d==y) or (b==y and d==t and c==x):
                return _merge([v for k,v in enumerate(rects) if k not in (i,j)]+[(a,b,r,t)])
    return rects


def groups(specs:list[Row]) -> list[list[int]]:
    by_product:dict[tuple[object,...],list[int]]=defaultdict(list)
    for i,s in enumerate(specs):
        by_product[s["sap_code"],s["size"],tuple(s["rotations"])].append(i)
    return list(by_product.values())


def _shapes(nx:int, ny:int, count:int) -> Iterator[tuple[int,int]]:
    # Include full rows, exact factors and the densest near-square tail.
    if nx*ny<=count:
        yield nx,ny
        return
    widths={1,min(count,nx), min(nx,isqrt(count)),min(nx,(count+ny-1)//ny)}
    for d in range(1,min(isqrt(count),128)+1):
        if count%d==0:
            widths.update((d,count//d))
    for width in sorted(widths):
        if width<=nx and width<=count:
            yield width,min(ny,count//width)


def build_layers(box:Size,specs:list[Row],groups_:list[list[int]],policy:int,deadline:float) -> list[Row]:
    """Pack rectangular runs, splitting each run back into its original instances."""
    pending=[list(reversed(g)) for g in groups_]
    w,d,h=box
    free=[(0,0,w,d)]
    z=0
    result:list[Row]=[]
    blocks=0
    large=len(specs)>1000
    variants=[]
    for g in groups_:
        s=specs[g[0]]
        options=[]
        seen=set()
        for rot in s["rotations"]:
            dims=oriented(s["size"],rot)
            if dims not in seen and fits(dims,box):
                seen.add(dims)
                options.append((rot,dims))
        if not options: return []
        variants.append(options)
    while len(result)<len(specs):
        surfaces:dict[int,list[Rect]]=defaultdict(list)
        while free:
            if monotonic()>=deadline or blocks>=256 or len(free)>64: return []
            choices=[]
            for k,ids in enumerate(pending):
                if not ids: continue
                if monotonic()>=deadline: return []
                options=variants[k]
                if policy>=4:
                    options=[options[(policy-4)%len(options)]]
                for rot,dims in options:
                    x,y,th=dims
                    if z+th>h: continue
                    for a,b,c,e in free:
                        nx,ny=(c-a)//x,(e-b)//y
                        if not nx or not ny: continue
                        for cols,rows in _shapes(nx,ny,len(ids)):
                            count=cols*rows
                            area=count*x*y
                            short=min(c-a-cols*x,e-b-rows*y)
                            gap=(c-a)*(e-b)-area
                            # Prefer matching top planes. Try short-side and area fits.
                            fit=(short,gap) if policy%2==0 else (gap,short)
                            prefix=((-area,) if policy%4==0 else
                              (-count,) if policy%4==1 else
                              (th,-area) if policy%4==2 else (-x*y,-area))
                            rank=(bool(surfaces and th not in surfaces),*prefix,*fit,abs(cols*x-rows*y),b,a,k)
                            choices.append((rank,k,rot,dims,cols,rows,(a,b,c,e)))
            if not choices: break
            _,k,rot,dims,cols,rows,(a,b,c,e)=min(choices)
            x,y,th=dims
            if cols*rows+len(result)==len(specs):
                # Center the final rectangular remainder within its support.
                a+= (c-a-cols*x)//2
                b+= (e-b-rows*y)//2
            rect=(a,b,a+cols*x,b+rows*y)
            for i in range(cols*rows):
                result.append(dict(type=pending[k].pop(),pos=(a+(i%cols)*x,b+(i//cols)*y,z),size=dims,rotation=rot))
            blocks+=1
            surfaces[th].append(rect)
            free=subtract(free,rect)
            if large and not any(pending): break
        if not surfaces: return []
        # A single common top plane prevents interleaved towers.
        height=max(surfaces,key=lambda th:sum((c-a)*(e-b) for a,b,c,e in surfaces[th]))
        z+=height
        free=_merge(surfaces[height])
    return result
