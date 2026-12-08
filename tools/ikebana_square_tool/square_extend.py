#!/usr/bin/env python3
"""Extend a portrait still-life photograph to a square at native resolution.

This is the reproducible workflow for the 4262 x 5683 ikebana photograph.
The included table_lighting_reference.png records only the broad lighting
of the two table extensions. The original photograph supplies all central
pixels and the native-resolution plaster and wood grain in the new side strips.

For another photograph of a similarly framed table and wall, provide a square
composition/lighting guide with --guide and adjust the table row parameters.
The guide may be small; it is used for broad side lighting only. No small guide
pixels are used as the final texture. Inspect each new photograph's result:
different compositions can need different donor choices or edge search ranges.

Dependencies: Python 3.10+, numpy, scipy, Pillow.
Usage: python3 square_extend.py IMG_3318.jpeg output.png
       python3 square_extend.py next.jpg next_square.png --guide draft_square.png
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps
from scipy.ndimage import gaussian_filter, gaussian_filter1d


def smoothstep(value: np.ndarray) -> np.ndarray:
    value = np.clip(value, 0, 1)
    return value * value * (3 - 2 * value)


def load_guide(path: Path, h: int, table_top: int, left_extent: int,
               right_extent: int) -> tuple[np.ndarray, np.ndarray]:
    """Accept either a complete square draft or the packaged side strips."""
    with Image.open(path) as guide_file:
        guide = ImageOps.exif_transpose(guide_file).convert("RGB")
        strip_size = (left_extent + right_extent, h - table_top)
        if guide.size == strip_size:
            strips = np.asarray(guide)
            return strips[:, :left_extent], strips[:, left_extent:]
        if guide.width != guide.height:
            raise ValueError("The guide must be square or the included side-strip format.")
        if guide.size != (h, h):
            guide = guide.resize((h, h), Image.Resampling.LANCZOS)
        whole = np.asarray(guide)
        return whole[table_top:, :left_extent], whole[table_top:, h-right_extent:]


def extend(source: np.ndarray, guide_path: Path, *,
           table_top_row: int | None = None,
           lip_row: int | None = None,
           lower_row: int | None = None,
           left_wood_x: int | None = None,
           right_wood_x: int | None = None) -> np.ndarray:
    h, w, channels = source.shape
    if channels != 3 or w >= h:
        raise ValueError("Supply a portrait RGB photo with height greater than width.")
    if not (0.69 < w/h < 0.82):
        raise ValueError("This preset expects a roughly 3:4 portrait composition.")
    sx, sy = w/4262.0, h/5683.0
    ix = lambda n: int(round(n*sx))
    iy = lambda n: int(round(n*sy))
    left = (h-w)//2
    right = left+w
    wall_overlap = ix(320)
    table_top = table_top_row if table_top_row is not None else iy(4763)
    lip = lip_row if lip_row is not None else iy(5460)
    lower = lower_row if lower_row is not None else iy(5592)
    left_donor = left_wood_x if left_wood_x is not None else ix(200)
    right_donor = right_wood_x if right_wood_x is not None else ix(550)
    if not (0 < wall_overlap < w//4 and table_top < lip < lower < h):
        raise ValueError("Check the table and front-board row values.")

    left_extent = left+wall_overlap
    right_extent = h-(right-wall_overlap)
    left_light, right_light = load_guide(
        guide_path,h,table_top,left_extent,right_extent
    )
    out = np.zeros((h,h,3),dtype=np.uint8)
    out[:,left:right] = source
    # The guide supplies only a slow color/light reference to the side table.
    out[table_top:,:left_extent] = left_light
    out[table_top:,right-wall_overlap:] = right_light

    # 1. Wall: transplant full-resolution plaster in its original direction;
    #    match the source's low-frequency lighting through the 320px overlap.
    warp_start = iy(4640)
    rows = np.arange(warp_start,table_top)
    shift = iy(36)
    shift_alpha = smoothstep((rows-warp_start)/max(1,iy(100)))[:,None,None]
    for x0,x1 in ((0,ix(1450)),(ix(2900),w)):
        out[warp_start:table_top,left+x0:left+x1] = np.clip(np.rint(
            (1-shift_alpha)*source[rows,x0:x1].astype(np.float32)
            +shift_alpha*source[rows-shift,x0:x1].astype(np.float32)
        ),0,255).astype(np.uint8)

    def wall_donor(x_start: int,x_stop: int) -> np.ndarray:
        donor=np.array(source[:table_top,x_start:x_stop],dtype=np.uint8)
        donor[warp_start:table_top]=np.clip(np.rint(
            (1-shift_alpha)*source[rows,x_start:x_stop].astype(np.float32)
            +shift_alpha*source[rows-shift,x_start:x_stop].astype(np.float32)
        ),0,255).astype(np.uint8)
        return donor

    def extend_wall(side: str) -> None:
        if side=="left":
            canvas_start,canvas_stop=0,left_extent
            donor_start=ix(95)
        else:
            canvas_start,canvas_stop=right-wall_overlap,h
            donor_start=w-(canvas_stop-canvas_start)-ix(95)
        extent=canvas_stop-canvas_start
        if donor_start<0 or donor_start+extent>w:
            raise ValueError("The wall donor range lies outside the source photo.")
        donor=wall_donor(donor_start,donor_start+extent).astype(np.float32)
        detail=donor-gaussian_filter(donor,sigma=(55*sy,90*sx,0))
        original_strip=(out[:table_top,left:left+ix(760)] if side=="left"
                        else out[:table_top,right-ix(760):right]).astype(np.float32)
        low=gaussian_filter(original_strip,sigma=(55*sy,100*sx,0))
        xstep=ix(400)
        if side=="left":
            boundary=low[:,:1]
            slope=(low[:,xstep:xstep+1]-boundary)/xstep
            distance=np.arange(left,0,-1,dtype=np.float32)
            reach=480*sx
            advance=reach*(1-np.exp(-distance/reach))
            desired=np.concatenate([boundary-slope*advance[None,:,None],
                                    low[:,:wall_overlap]],axis=1)
            original_alpha=np.zeros(extent,dtype=np.float32)
            original_alpha[left:]=smoothstep(np.arange(wall_overlap)/(wall_overlap-1))
        else:
            boundary=low[:,-1:]
            slope=(boundary-low[:,-xstep-1:-xstep])/xstep
            distance=np.arange(1,h-right+1,dtype=np.float32)
            reach=480*sx
            advance=reach*(1-np.exp(-distance/reach))
            desired=np.concatenate([low[:,-wall_overlap:],
                                    boundary+slope*advance[None,:,None]],axis=1)
            original_alpha=np.zeros(extent,dtype=np.float32)
            original_alpha[:wall_overlap]=1-smoothstep(
                np.arange(wall_overlap)/(wall_overlap-1))
        candidate=desired+detail
        region=out[:table_top,canvas_start:canvas_stop].astype(np.float32)
        alpha=original_alpha[None,:,None]
        out[:table_top,canvas_start:canvas_stop]=np.clip(np.rint(
            candidate*(1-alpha)+region*alpha),0,255).astype(np.uint8)

    extend_wall("left")
    extend_wall("right")

    # 2. Front board: detect its bright upper lip and lower border in the
    #    original; extend their natural curves and scale each donor column
    #    between the back line, lip and lower border independently.
    def detect_board_edges(x_start: int,x_stop: int) -> tuple[np.ndarray,np.ndarray]:
        base_y=iy(5430)
        luminance=(source[base_y:iy(5680),x_start:x_stop].astype(np.float32)
                   *np.array([.2126,.7152,.0722],dtype=np.float32)).sum(2)
        smooth=gaussian_filter(luminance,sigma=(2*sy,22*sx))
        upper=lip+smooth[iy(30):iy(90)].argmax(axis=0)
        step=iy(4)
        vertical_change=smooth[step:]-smooth[:-step]
        bottom=lower+vertical_change[iy(160):iy(236)].argmin(axis=0)
        return (gaussian_filter1d(upper.astype(np.float32),9*sx),
                gaussian_filter1d(bottom.astype(np.float32),9*sx))

    left_edges=detect_board_edges(0,wall_overlap)
    right_edges=detect_board_edges(w-wall_overlap,w)
    left_mid=(left_edges[0]+left_edges[1])/2
    right_mid=(right_edges[0]+right_edges[1])/2
    span=ix(160)
    left_slope=np.polyfit(np.arange(span),left_mid[:span],1)[0]
    right_slope=np.polyfit(np.arange(span),right_mid[-span:],1)[0]
    curve_coefficient=-.000005*sy/(sx*sx)
    left_offset=np.arange(-left,0,dtype=np.float32)
    right_offset=np.arange(1,h-right+1,dtype=np.float32)
    left_rise=left_slope*left_offset+curve_coefficient*left_offset**2
    right_rise=right_slope*right_offset+curve_coefficient*right_offset**2

    def extend_table(side: str) -> None:
        if side=="left":
            canvas_start,canvas_stop=0,left_extent
            donor_start=left_donor
            target_upper=np.concatenate([left_edges[0][0]+left_rise,left_edges[0]])
            target_lower=np.concatenate([left_edges[1][0]+left_rise,left_edges[1]])
        else:
            canvas_start,canvas_stop=right-wall_overlap,h
            donor_start=right_donor
            target_upper=np.concatenate([right_edges[0],right_edges[0][-1]+right_rise])
            target_lower=np.concatenate([right_edges[1],right_edges[1][-1]+right_rise])
        extent=canvas_stop-canvas_start
        if donor_start<0 or donor_start+extent>w:
            raise ValueError("The wood donor range lies outside the source photo.")
        donor_upper,donor_lower=detect_board_edges(donor_start,donor_start+extent)
        y=np.arange(table_top,h,dtype=np.float32)[:,None]
        tu,tl=target_upper[None,:],target_lower[None,:]
        du,dl=donor_upper[None,:],donor_lower[None,:]
        mapped_y=np.where(
            y<=tu,
            table_top+(y-table_top)*(du-table_top)/(tu-table_top),
            np.where(y<=tl,
                     du+(y-tu)*(dl-du)/(tl-tu),
                     dl+(y-tl)*(h-1-dl)/(h-1-tl)))
        mapped_y=np.clip(mapped_y,table_top,h-1)
        y0=np.floor(mapped_y).astype(np.int32)
        y1=np.minimum(y0+1,h-1)
        x=np.arange(donor_start,donor_start+extent)[None,:]
        frac=(mapped_y-y0)[:,:,None]
        donor=(1-frac)*source[y0,x].astype(np.float32)+frac*source[y1,x].astype(np.float32)
        target=out[table_top:,canvas_start:canvas_stop].astype(np.float32)
        broad_target=gaussian_filter(target,sigma=(90*sy,175*sx,0))
        broad_donor=gaussian_filter(donor,sigma=(90*sy,175*sx,0))
        candidate=donor+(broad_target-broad_donor)
        alpha=np.zeros(extent,dtype=np.float32)
        if side=="left":
            alpha[left:]=smoothstep(np.arange(wall_overlap)/(wall_overlap-1))
        else:
            alpha[:wall_overlap]=1-smoothstep(
                np.arange(wall_overlap)/(wall_overlap-1))
        out[table_top:,canvas_start:canvas_stop]=np.clip(np.rint(
            candidate*(1-alpha[None,:,None])+target*alpha[None,:,None]
        ),0,255).astype(np.uint8)

    extend_table("left")
    extend_table("right")

    # 3. Rear edge: fit a parabola to unobstructed original sections and
    #    restore source pixels where they can meet it. Remap only the narrow
    #    upper table strip on the synthesized sides. The existing front-board
    #    geometry and sunlight, including the natural triangular highlights,
    #    are deliberately retained.
    lum=(source[iy(4670):iy(4900)].astype(np.float32)
         *np.array([.2126,.7152,.0722],dtype=np.float32)).sum(2)
    blur=gaussian_filter(lum,sigma=(2.3*sy,15*sx))
    step=iy(4)
    change=blur[step:]-blur[:-step]
    observed=iy(4712)+change[iy(40):iy(160)].argmin(axis=0)
    observed=gaussian_filter1d(observed.astype(np.float32),15*sx)
    visible_x=np.r_[np.arange(ix(250),ix(1500)),
                    np.arange(ix(2950),ix(4050))]
    model=np.polyfit(visible_x,observed[visible_x],2)
    curve=np.polyval(model,np.arange(h)-left).astype(np.float32)

    mid=ix(400)
    out[:table_top,left+mid:right-mid]=source[:table_top,mid:w-mid]
    first_original=ix(250)
    for side in ("left","right"):
        if side=="left":
            xs=np.arange(first_original,mid)
            a=smoothstep((xs-first_original)/(mid-first_original-1))
        else:
            xs=np.arange(w-mid,w-first_original)
            a=1-smoothstep((xs-(w-mid))/(mid-first_original-1))
        canvas_x=left+xs
        for y in range(iy(4640),table_top):
            above=y<curve[canvas_x]
            selected=canvas_x[above]
            if len(selected):
                weights=a[above,None]
                out[y,selected]=np.clip(np.rint(
                    (1-weights)*out[y,selected].astype(np.float32)
                    +weights*source[y,xs[above]].astype(np.float32)
                ),0,255).astype(np.uint8)

    end_warp=iy(5100)
    for side in ("left","right"):
        if side=="left":
            canvas_x=np.arange(0,left+mid)
            source_x=canvas_x-left
            inside=source_x>=0
            original_alpha=smoothstep(np.clip(source_x,0,None)/mid)
            actual_top=np.maximum(curve[canvas_x],
                                  iy(4853)-.71*(sy/sx)*source_x)
        else:
            canvas_x=np.arange(right-mid,h)
            source_x=canvas_x-left
            inside=source_x<w
            original_alpha=smoothstep(np.clip(w-1-source_x,0,None)/mid)
            actual_top=np.maximum(curve[canvas_x],
                                  iy(4860)-.66*(sy/sx)*(w-1-source_x))
        edge=curve[canvas_x]
        first=int(np.floor(edge.min()))
        y=np.arange(first,end_warp,dtype=np.float32)[:,None]
        edge2d=edge[None,:]
        mapped=table_top+(y-edge2d)*(end_warp-table_top)/(end_warp-edge2d)
        mapped=np.clip(mapped,table_top,end_warp)
        y0=np.floor(mapped).astype(np.int32)
        y1=np.minimum(y0+1,end_warp)
        f=(mapped-y0)[:,:,None]
        candidate=((1-f)*out[y0,canvas_x[None,:]].astype(np.float32)
                   +f*out[y1,canvas_x[None,:]].astype(np.float32))
        base=out[first:end_warp,canvas_x].astype(np.float32)
        wood_progress=(y-actual_top[None,:])/(1+60*sy*(1-original_alpha[None,:]))
        alpha=original_alpha[None,:]*smoothstep(wood_progress)
        alpha[:,~inside]=0
        clipped_x=np.clip(source_x,0,w-1)
        original=source[first:end_warp,clipped_x].astype(np.float32)
        replacement=candidate*(1-alpha[:,:,None])+original*alpha[:,:,None]
        region=np.where((y>=edge2d)[:,:,None],replacement,base)
        out[first:end_warp,canvas_x]=np.clip(np.rint(region),0,255).astype(np.uint8)

    assert out.shape==(h,h,3)
    assert np.array_equal(out[:,left+ix(1450):left+ix(2900)],
                          source[:,ix(1450):ix(2900)])
    return out


def main() -> None:
    parser=argparse.ArgumentParser(description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("input",type=Path,help="original portrait image")
    parser.add_argument("output",type=Path,help="square PNG output")
    parser.add_argument("--guide",type=Path,
        help="square composition guide for a new photo; the included side reference is used by default")
    parser.add_argument("--table-top",type=int,help="approximate tabletop back row")
    parser.add_argument("--front-lip",type=int,help="approximate bright front lip row")
    parser.add_argument("--front-bottom",type=int,help="approximate lower edge row")
    parser.add_argument("--left-wood-x",type=int,help="left wood donor x-coordinate in original")
    parser.add_argument("--right-wood-x",type=int,help="right wood donor x-coordinate in original")
    parser.add_argument("--min-mb",type=float,default=10,
        help="minimum PNG size in decimal MB (default 10; 0 disables)")
    args=parser.parse_args()
    if args.output.suffix.lower()!=".png":
        parser.error("The output path must end in .png")
    with Image.open(args.input) as image_file:
        image=ImageOps.exif_transpose(image_file)
        original=np.asarray(image.convert("RGB"))
        icc=image_file.info.get("icc_profile")
    guide=args.guide
    if guide is None:
        if original.shape[:2]!=(5683,4262):
            parser.error("For a new photo, provide a matching square --guide image.")
        guide=Path(__file__).resolve().parent/"table_lighting_reference.png"
    if not guide.is_file():
        parser.error(f"Cannot find lighting reference: {guide}")
    print(f"Building {original.shape[0]} x {original.shape[0]} square from {args.input}",flush=True)
    result=extend(original,guide,table_top_row=args.table_top,
                  lip_row=args.front_lip,lower_row=args.front_bottom,
                  left_wood_x=args.left_wood_x,right_wood_x=args.right_wood_x)
    args.output.parent.mkdir(parents=True,exist_ok=True)
    saved=Image.fromarray(result,"RGB")
    save_options={"compress_level":5}
    if icc:
        save_options["icc_profile"]=icc
    saved.save(args.output,**save_options)
    if args.min_mb>0 and args.output.stat().st_size<=args.min_mb*1_000_000:
        save_options["compress_level"]=0
        saved.save(args.output,**save_options)
    print(f"Saved {args.output}: {saved.width} x {saved.height}, "
          f"{args.output.stat().st_size/1_000_000:.2f} MB")


if __name__=="__main__":
    main()
