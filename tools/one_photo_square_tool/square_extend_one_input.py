#!/usr/bin/env python3
"""Extend a similarly framed wall-and-wood-table portrait to a square.

One input image, no guide or parameters. Detect the table's three visible
horizontal edges, center the original, extend wall/table at native resolution,
and save a PNG square with side length equal to the input height.

Dependencies: Python 3.10+, numpy, scipy, Pillow.
Usage: python3 square_extend_one_input.py portrait.jpg
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps
from scipy.ndimage import gaussian_filter, gaussian_filter1d, median_filter


def smoothstep(value: np.ndarray) -> np.ndarray:
    value = np.clip(value, 0, 1)
    return value * value * (3 - 2 * value)


def detect_rows(source: np.ndarray) -> tuple[int,int,int]:
    """Find the rear tabletop edge and the two front-board edges."""
    h,w=source.shape[:2]
    sy=h/5683.0
    iy=lambda n:int(round(n*sy))
    xs=np.r_[np.arange(round(.08*w),round(.28*w)),
             np.arange(round(.72*w),round(.92*w))]
    # Horizontal averaging suppresses flowers, knots and plaster texture.
    profile=(source[:,xs].astype(np.float32)
             *np.array([.2126,.7152,.0722],dtype=np.float32)).sum(2).mean(1)
    profile=gaussian_filter1d(profile,max(1,2*sy))
    change=np.diff(profile)
    r0,r1=int(.70*h),int(.91*h)
    rear=r0+int(np.argmin(change[r0:r1]))
    l0,l1=rear+iy(450),min(h-iy(130),rear+iy(950))
    lip=l0+int(np.argmax(change[l0:l1]))
    b0,b1=lip+iy(45),h-iy(3)
    bottom=b0+int(np.argmin(change[b0:b1]))
    # Reproduce the internal row coordinates used by the front-line detector.
    return (rear+iy(5),lip-iy(30),bottom-iy(43))


def extend(source: np.ndarray) -> np.ndarray:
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
    table_top,lip,lower=detect_rows(source)
    left_donor=ix(200)
    right_donor=ix(550)
    if not (0 < wall_overlap < w//4 and table_top < lip < lower < h):
        raise ValueError("Check the table and front-board row values.")

    left_extent = left+wall_overlap
    right_extent = h-(right-wall_overlap)
    # Mirror only the broad lighting target. Fine wall/wood texture later
    # comes from same-direction native-resolution donor regions. The
    # original's angled table corners have wall pixels near the back edge;
    # sample clean wood from slightly farther down for this light target.
    reference_y=np.arange(table_top,h)
    local=reference_y-table_top
    offset=np.rint(iy(115)*(1-smoothstep(local/max(1,iy(150))))).astype(np.int32)
    clean=source[np.minimum(reference_y+offset,h-1)]
    left_light=np.concatenate((
        clean[:,np.arange(left-1,-1,-1)],
        clean[:,:wall_overlap]),axis=1)
    right_light=np.concatenate((
        clean[:,w-wall_overlap:],
        clean[:,np.arange(w-1,w-1-(h-right),-1)]),axis=1)
    out = np.zeros((h,h,3),dtype=np.uint8)
    out[:,left:right] = source
    # The derived image supplies only a slow color/light reference to the side table.
    out[table_top:,:left_extent] = left_light
    out[table_top:,right-wall_overlap:] = right_light

    # 1. Wall: transplant full-resolution plaster in its original direction;
    #    match the source's low-frequency lighting through the 320px overlap.
    warp_start = table_top-iy(123)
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

    def select_clean_wall_start(preferred: int, extent: int) -> int:
        """Avoid copying foliage into a side wall extension."""
        options=list(dict.fromkeys((preferred,ix(95),
                                     w-extent-ix(95),w-extent)))
        def foreground_score(start: int) -> float:
            if start<0 or start+extent>w:
                return float("inf")
            block=source[:table_top:8,start:start+extent:8].astype(np.float32)
            maximum=block.max(axis=2)
            saturation=(maximum-block.min(axis=2))/(maximum+1)
            return float(np.maximum(saturation-.24,0).mean())
        baseline=foreground_score(preferred)
        best=min(options,key=foreground_score)
        return best if baseline>.003 and foreground_score(best)<baseline*.4 else preferred

    def extend_wall(side: str) -> None:
        if side=="left":
            canvas_start,canvas_stop=0,left_extent
            donor_start=ix(95)
        else:
            canvas_start,canvas_stop=right-wall_overlap,h
            donor_start=w-(canvas_stop-canvas_start)-ix(95)
        extent=canvas_stop-canvas_start
        donor_start=select_clean_wall_start(donor_start,extent)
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
        base_y=lip-iy(30)
        luminance=(source[base_y:h-iy(3),x_start:x_stop].astype(np.float32)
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

    # Fit the photographed board's actual lower arc over its full width.
    # The short local tangent formerly used here over-curved one extension
    # and flattened the other. The front lip and bottom border are two edges
    # of the same plank, so continue both with the same global displacement.
    lower_y0=max(0,lower-iy(50))
    lower_y1=min(h,lower+iy(100))
    lower_lum=(source[lower_y0:lower_y1].astype(np.float32)
               *np.array([.2126,.7152,.0722],dtype=np.float32)).sum(2)
    lower_blur=gaussian_filter(lower_lum,
                               sigma=(max(1,1.4*sy),max(1,8*sx)))
    step=max(1,iy(3))
    vertical_change=lower_blur[step:]-lower_blur[:-step]
    photographed_lower=lower_y0+vertical_change.argmin(axis=0)
    photographed_lower=median_filter(photographed_lower,
                                      size=max(3,ix(31)|1))
    photographed_lower=gaussian_filter1d(
        photographed_lower.astype(np.float32),max(1,12*sx))
    fit_x=np.arange(ix(100),w-ix(100))
    lower_model=np.polyfit(fit_x,photographed_lower[fit_x],2)
    residual=photographed_lower[fit_x]-np.polyval(lower_model,fit_x)
    inliers=np.abs(residual)<max(2,iy(8))
    if inliers.sum()>w//2:
        lower_model=np.polyfit(fit_x[inliers],photographed_lower[fit_x[inliers]],2)
    left_edges=(left_edges[0],photographed_lower[:wall_overlap])
    right_edges=(right_edges[0],photographed_lower[w-wall_overlap:])
    left_x=np.arange(-left,0,dtype=np.float32)
    right_x=np.arange(w,w+(h-right),dtype=np.float32)
    left_rise=np.polyval(lower_model,left_x)-np.polyval(lower_model,0)
    right_rise=np.polyval(lower_model,right_x)-np.polyval(lower_model,w-1)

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
        donor_upper,_=detect_board_edges(donor_start,donor_start+extent)
        donor_lower=photographed_lower[donor_start:donor_start+extent]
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
    lum=(source[table_top-iy(93):table_top+iy(137)].astype(np.float32)
         *np.array([.2126,.7152,.0722],dtype=np.float32)).sum(2)
    blur=gaussian_filter(lum,sigma=(2.3*sy,15*sx))
    step=iy(4)
    change=blur[step:]-blur[:-step]
    observed=(table_top-iy(51))+change[iy(40):iy(160)].argmin(axis=0)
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
        for y in range(warp_start,table_top):
            above=y<curve[canvas_x]
            selected=canvas_x[above]
            if len(selected):
                weights=a[above,None]
                out[y,selected]=np.clip(np.rint(
                    (1-weights)*out[y,selected].astype(np.float32)
                    +weights*source[y,xs[above]].astype(np.float32)
                ),0,255).astype(np.uint8)

    end_warp=table_top+iy(337)
    for side in ("left","right"):
        if side=="left":
            canvas_x=np.arange(0,left+mid)
            source_x=canvas_x-left
            inside=source_x>=0
            original_alpha=smoothstep(np.clip(source_x,0,None)/mid)
            actual_top=np.maximum(curve[canvas_x],
                                  table_top+iy(90)-.71*(sy/sx)*source_x)
        else:
            canvas_x=np.arange(right-mid,h)
            source_x=canvas_x-left
            inside=source_x<w
            original_alpha=smoothstep(np.clip(w-1-source_x,0,None)/mid)
            actual_top=np.maximum(curve[canvas_x],
                                  table_top+iy(97)-.66*(sy/sx)*(w-1-source_x))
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
        # Fractional pixel coverage avoids a one-pixel staircase along the
        # shallow rear table curve, without blurring wall or wood texture.
        coverage=np.clip(y-edge2d+.5,0,1)[:,:,None]
        region=base*(1-coverage)+replacement*coverage
        out[first:end_warp,canvas_x]=np.clip(np.rint(region),0,255).astype(np.uint8)

    assert out.shape==(h,h,3)
    assert np.array_equal(out[:,left+ix(1450):left+ix(2900)],
                          source[:,ix(1450):ix(2900)])
    return out


def main() -> None:
    parser=argparse.ArgumentParser(description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("input",type=Path,help="original portrait image")
    parser.add_argument("output",type=Path,nargs="?",help="optional square PNG output")
    args=parser.parse_args()
    output=args.output or args.input.with_name(args.input.stem+"_square.png")
    if output.suffix.lower()!=".png":
        parser.error("The output path must end in .png")
    with Image.open(args.input) as image_file:
        image=ImageOps.exif_transpose(image_file)
        original=np.asarray(image.convert("RGB"))
        icc=image_file.info.get("icc_profile")
    print(f"Building {original.shape[0]} x {original.shape[0]} square from {args.input}",flush=True)
    result=extend(original)
    output.parent.mkdir(parents=True,exist_ok=True)
    saved=Image.fromarray(result,"RGB")
    save_options={"compress_level":5}
    if icc:
        save_options["icc_profile"]=icc
    saved.save(output,**save_options)
    if output.stat().st_size<=10_000_000:
        save_options["compress_level"]=0
        saved.save(output,**save_options)
    print(f"Saved {output}: {saved.width} x {saved.height}, "
          f"{output.stat().st_size/1_000_000:.2f} MB")


if __name__=="__main__":
    main()
