# SPDX-License-Identifier: GPL-3.0-only OR CC-BY-NC-SA-4.0
"""Compile the RFC v0.2 (6f3a1d7 Eye Rev 3) scenario vectors into standalone C11 assertions."""
from pathlib import Path
import json

data = json.loads(Path(__file__).with_name("bh02d_rfc_v02_test_vectors.json").read_text(encoding="utf-8"))
if data.get("version") not in ("1.1.0", "1.2.0") or data.get("license") != "GPL-3.0-only OR CC-BY-NC-SA-4.0":
    raise ValueError("Unexpected vector version or license")
cases = data["scenarios"]
if [x["id"].split("_")[0] for x in cases] != [f"S{i}" for i in range(1, 9)]:
    raise ValueError("Expected exactly scenarios S1 through S8 in order")


def emit_steps(steps):
    for f in steps:
        inp = f.get("input_before")
        if inp:
            print(f'input({inp["action"]});')
        print("{E7Candidate v[]={")
        for v in f["candidates"]:
            values = [v[k] for k in ("track_id", "score", "bank", "head", "part", "eye_side", "parent_index", "flags")]
            print("{{" + ",".join(map(str, v["box"].values())) + "}," + ",".join(map(str, values)) + "},")
        print(f'}}; step(v,{len(f["candidates"])},{f["default_index"]},{f["keep_mask"]},{f["frame_id"]},{f["timestamp_us"]});')
        pk = f["expected_pick"]
        print(f'CHECK(pick.primary=={pk["primary"]} && pick.secondary=={pk["secondary"]});')
        st = f.get("expected_state", {})
        if "active_side" in st:
            print(f'CHECK(b.side=={st["active_side"]});')
        if "opposite_count" in st:
            print(f'CHECK(b.opposite=={st["opposite_count"]});')
        if "manual_side" in st:
            print(f'CHECK(b.manual=={st["manual_side"]});')
        if "timing" in st:
            print(f'CHECK(b.timing=={int(st["timing"])});')
        if "paired" in st:
            print(f'CHECK(b.paired=={int(st["paired"])});')
        print("}")


print("""// SPDX-License-Identifier: GPL-3.0-only OR CC-BY-NC-SA-4.0
#include "bh02d.h"
#include <stdio.h>
#include <stdlib.h>
#define CHECK(cond) do { if (!(cond)) { fprintf(stderr,"line %d: %s\\n",__LINE__,#cond); abort(); } } while (0)
static Bh02d b;
static E7Pick pick;
static unsigned seq;
static void reset(void) {
    E7Session s={.epoch=100,.model=754,.enabled=bh02d.capabilities,.min_eye_px=2};
    CHECK(e7_af_revision_ok(&bh02d));
    CHECK(!bh02d.on_activate(&b,&s));
}
static void input(unsigned action) {
    E7Input i={100,++seq,action,0};
    CHECK(!bh02d.on_input(&b,&i));
}
static void step(E7Candidate *v,unsigned n,unsigned d,unsigned keep,unsigned id,uint64_t us) {
    E7Frame f={100,id,us,n,d,384,256,v};
    E7Ranking r={.keep=keep};
    for (unsigned i=0;i<n;++i) r.score[i]=v[i].score;
    CHECK(!bh02d.on_frame(&b,&f) && !bh02d.pick(&b,&f,&r,&pick));
    CHECK(pick.secondary==65535 || (pick.primary!=pick.secondary &&
           v[pick.primary].parent_index==v[pick.secondary].parent_index));
    CHECK(r.keep==keep);
}
static void eyes(unsigned x,unsigned w,unsigned l,unsigned r,uint64_t t) {
    E7Candidate v[3]={
        {{x-w/2,96,x+w/2,144},1,980,0,0,1,0,255,0},
        {{l-5,115,l+5,125},1,960,0,0,2,0,0,0},
        {{r-5,115,r+5,125},1,955,1,0,2,0,0,0}};
    step(v,r ? 3:2,1,r ? 7:3,b.frame+1,t);
}
int main(void) {
    CHECK(e7_af_revision_ok(&bh02d) && bh02d.revision==3u);
    CHECK(!bh02d_admit((BhDetection){100,100,0,8},950,600,2));
    CHECK(!bh02d_admit((BhDetection){100,100,8,0},950,600,2));
    CHECK(bh02d_admit((BhDetection){100,100,7,8},950,600,8));
    CHECK(!bh02d_admit((BhDetection){100,100,6,6},950,600,8));
    CHECK(bh02d_admit((BhDetection){100,100,6,6},950,600,2));
""")

for i, s in enumerate(cases, 1):
    print("reset();")
    if i == 1:
        for c in s["cases"]:
            vals = ",".join(map(str, c["detector_input_cxcywh"]))
            off = ",".join(map(str, c["roi_offset_q10_xy"]))
            print(f'{{ BhDetection a=bh02d_transform((BhDetection){{{vals}}},{c["effective_roi_scale_q10"]},{off});')
            bx = c["common_plane_box"]
            print(f'CHECK(a.x-a.w/2=={bx["x0"]} && a.y-a.h/2=={bx["y0"]} && a.w=={bx["x1"]-bx["x0"]} && a.h=={bx["y1"]-bx["y0"]});')
            for name, mode in [("stock_extent_8", 1), ("patched_extent_2", 6)]:
                print(f'CHECK(bh02d_admit(a,{c["rank"]},{s["rank_threshold_search"]},bh02d_extent({mode},12,8))=={int(c["expected_admit_"+name])});')
            print("}")
    elif i in (2, 3, 4, 8):
        emit_steps(s["steps"])
    elif i in (5, 6):
        for sc in s["subcases"]:
            print("reset();")
            emit_steps(sc["steps"])
    elif i == 7:
        emit_steps(s["frames"])
    print('bh02d.on_deactivate(&b,E7_STOP_MEDIA);CHECK(!b.epoch);puts("PASS ' + s["id"] + '");')

print("""/* Dual-bank same-eye deduplication regression. */
reset();
eyes(104,100,80,80,1);
CHECK(pick.primary==1 && pick.secondary==65535 && !b.paired && b.side==1);
{
    E7Candidate v[4]={
        {{54,96,154,144},1,980,0,0,1,0,255,0},
        {{75,115,85,125},1,960,0,0,2,0,0,0},
        {{77,116,87,126},1,958,1,0,2,0,0,0},
        {{123,115,133,125},1,955,1,0,2,0,0,0}};
    step(v,4,1,15,b.frame+1,2);
    CHECK(pick.primary==1 && pick.secondary==3 && b.paired && b.side==1);
}
{
    E7Candidate v[3]={
        {{54,96,154,144},1,980,0,0,1,0,255,0},
        {{75,115,85,125},1,960,0,0,2,0,0,0},
        {{77,117,83,123},1,958,1,0,2,0,0,0}};
    step(v,3,1,7,b.frame+1,3);
    CHECK(pick.primary==1 && pick.secondary==65535 && b.opposite==0);
}
{
    E7Candidate v[3]={
        {{54,96,154,144},1,980,0,0,1,0,255,0},
        {{123,115,133,125},1,960,0,0,2,0,0,0},
        {{124,115,134,125},1,958,1,0,2,0,0,0}};
    step(v,3,1,7,b.frame+1,4);
    CHECK(pick.primary==65535 && pick.secondary==65535 && b.side==1 && b.opposite==1);
}
{
    reset();
    E7Candidate v[3]={
        {{39,96,139,144},2,980,0,0,1,0,255,0},
        {{80,115,90,125},2,960,0,0,2,0,0,0},
        {{88,115,98,125},2,955,1,0,2,0,0,0}};
    step(v,3,1,7,b.frame+1,10);
    CHECK(pick.primary==1 && pick.secondary==2 && b.paired);
    reset();
    E7Candidate tilt[3]={
        {{60,80,140,160},3,980,0,0,1,0,255,0},
        {{95,100,105,110},3,960,0,0,2,0,0,0},
        {{95,130,105,140},3,955,1,0,2,0,0,0}};
    step(tilt,3,1,7,b.frame+1,11);
    CHECK(pick.primary==1 && pick.secondary==2 && b.paired);
}
bh02d.on_deactivate(&b,E7_STOP_MEDIA);CHECK(!b.epoch);puts("PASS S9_dual_bank_same_eye_dedup");
return 0;}""")
