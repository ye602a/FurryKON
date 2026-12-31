// SPDX-License-Identifier: GPL-3.0-only OR CC-BY-NC-SA-4.0
/* BH-02d for the 384 x 256 common AF plane. No firmware addresses, card
 * readers, allocation or mutable global state. A Port may copy Bh02d to
 * make a provisional decision and discard it on a generation mismatch. */
#include "bh02d.h"
#define NONE E7_AF_NO_INDEX
#define CAPS (E7_AF_PICK|E7_AF_PAIR|E7_AF_PARENT|E7_AF_INPUT|E7_AF_EYE_ADMISSION|E7_AF_TWO_BANKS)
_Static_assert(E7_AF_API_V0==0 && E7_AF_REVISION==2,"RFC v0.2 AF revision");

static int scale(int x,int q,int delta) {
    int64_t a=(int64_t)x*q+delta;
    return (int)((a+(a<0 ? -512:512))/1024);
}
static int trim(int c,int s,int limit);
BhDetection bh02d_transform(BhDetection in,int q,int xq,int yq) {
    int x=scale(in.x,q,xq),y=scale(in.y,q,yq);
    return (BhDetection){x,y,trim(x,scale(in.w,q,0),384),trim(y,scale(in.h,q,0),256)};
}
static int trim(int c,int s,int limit) {
    int low=c-s/2,high=low+s-limit+1;
    return s+2*(low<0 ? low:0)-2*(high>0 ? high:0);
}
bool bh02d_admit(BhDetection in,unsigned score,unsigned threshold,unsigned extent) {
    return score>=threshold && (in.w>=(int)extent || in.h>=(int)extent);
}
unsigned bh02d_extent(unsigned mode,unsigned part,unsigned native_extent) {
    return mode==6 && part==12 ? 2:native_extent;
}

static int32_t activate(void *ptr,const E7Session *session) {
    if (!ptr || !session || !session->epoch || session->model!=754 ||
        (session->enabled&CAPS)!=CAPS || session->min_eye_px!=2) return E7_AF_FAULT;
    *(Bh02d *)ptr=(Bh02d){.epoch=session->epoch};
    return E7_AF_OK;
}
static void deactivate(void *ptr,uint32_t reason) {
    (void)reason;
    if (ptr) *(Bh02d *)ptr=(Bh02d){0};
}
static int32_t input(void *ptr,const E7Input *e) {
    Bh02d *b=ptr;
    if (!b || !e || !b->epoch || b->epoch!=e->epoch || e->reserved ||
        e->sequence<=b->sequence || !e->action || e->action>E7_AF_CANCEL) return E7_AF_PASS;
    b->manual=e->action==E7_AF_CANCEL ? 0:e->action;
    b->sequence=e->sequence;
    b->opposite=0;
    b->timing=false;
    return E7_AF_OK;
}
static BhPoint center(E7Box z) {
    return (BhPoint){(z.x0+z.x1)/2,(z.y0+z.y1)/2};
}
static BhPoint sub(BhPoint a,BhPoint b) { return (BhPoint){a.x-b.x,a.y-b.y}; }
static int64_t dot(BhPoint a,BhPoint b) { return (int64_t)a.x*b.x+(int64_t)a.y*b.y; }
static int64_t dist(BhPoint a,BhPoint b) { BhPoint d=sub(a,b); return dot(d,d); }
static bool same_eye(E7Box u,E7Box v) {
    BhPoint cu=center(u),cv=center(v);
    if (cu.x==cv.x && cu.y==cv.y) return true;
    int ix0=u.x0>v.x0 ? u.x0:v.x0,iy0=u.y0>v.y0 ? u.y0:v.y0;
    int ix1=u.x1<v.x1 ? u.x1:v.x1,iy1=u.y1<v.y1 ? u.y1:v.y1;
    if (ix1<=ix0 || iy1<=iy0) return false;
    uint64_t inter=(uint64_t)(ix1-ix0)*(uint64_t)(iy1-iy0);
    uint64_t au=(uint64_t)(u.x1-u.x0)*(uint64_t)(u.y1-u.y0);
    uint64_t av=(uint64_t)(v.x1-v.x0)*(uint64_t)(v.y1-v.y0);
    return 2u*inter>=(au<av ? au:av);
}
static bool eye(const E7Candidate *c) {
    return c->part==E7_PART_EYE_LEFT || c->part==E7_PART_EYE_RIGHT;
}
static int32_t frame(void *ptr,const E7Frame *f) {
    const Bh02d *b=ptr;
    if (!b || !f || !b->epoch || f->epoch!=b->epoch || f->frame_id<=b->frame ||
        f->timestamp_us<b->time || f->width!=384 || f->height!=256 ||
        !f->candidates || f->count>32 || f->default_index>=f->count) return E7_AF_PASS;
    for (unsigned i=0;i<f->count;i++) {
        const E7Candidate *c=f->candidates+i;
        E7Box box=c->box;
        unsigned p=c->parent_index;
        if (c->flags || c->bank>1 || c->eye_side>E7_SIDE_RIGHT || c->part>E7_PART_BODY ||
            box.x1<=box.x0 || box.y1<=box.y0 || box.x1>384 || box.y1>256 ||
            (p!=E7_AF_NO_PARENT && (p>=f->count || p==i || f->candidates[p].part!=E7_PART_HEAD)))
            return E7_AF_FAULT;
    }
    return E7_AF_OK;
}
static void choose_pair(Bh02d *b,BhPoint h,BhPoint l,BhPoint r,uint64_t t) {
    BhPoint axis=sub(r,l);
    int64_t a=dot(sub(h,l),axis),c=dot(sub(r,h),axis);
    if (a<0) a=-a;
    if (c<0) c=-c;
    if (b->manual) b->side=b->manual;
    if (!b->side) b->side=a<=c ? 1:2;
    if (!b->manual && (b->side==1 ? 5*a>9*c:5*c>9*a)) {
        if (!b->timing) { b->since=t; b->timing=true; }
        if (t-b->since>=400001) { b->side=3-b->side; b->timing=false; }
    } else b->timing=false;
    b->paired=true;
    b->head=h;
    b->eye[0]=l; b->eye[1]=r;
    b->opposite=b->age=0;
}
static bool choose_single(Bh02d *b,BhPoint h,BhPoint e,unsigned width) {
    b->timing=false;
    if (!b->side || ++b->age>18) {
        b->side=e.x<=h.x ? 1:2;
        b->paired=false;
        b->age=b->opposite=0;
    } else {
        unsigned i=b->side-1;
        BhPoint u=sub(e,sub(h,b->head));
        bool other=b->paired && dist(b->eye[0],b->eye[1]) ?
            dist(u,b->eye[i])>dist(u,b->eye[1-i]) : 64*dist(e,b->eye[i])>25*width*width;
        if (other) {
            if (++b->opposite<4) return false;
            b->side=3-b->side;
        }
    }
    b->opposite=0;
    if (!b->paired) b->eye[b->side-1]=e;
    return true;
}
static int32_t pick(void *ptr,const E7Frame *f,const E7Ranking *r,E7Pick *out) {
    Bh02d *b=ptr;
    if (!r || !out) return E7_AF_FAULT;
    int32_t rc=frame(b,f);
    if (rc) return rc;
    const E7Candidate *v=f->candidates;
    unsigned parent=f->default_index;
    if (eye(v+parent)) parent=v[parent].parent_index;
    if (parent>=f->count || v[parent].part!=E7_PART_HEAD || !(r->keep&(1u<<parent)))
        return E7_AF_PASS;
    const E7Candidate *head=v+parent;
    BhPoint h=center(head->box);
    unsigned a=NONE,c=NONE;
    for (unsigned j=0;j<f->count;j++) {
        if (!(r->keep&(1u<<j)) || !eye(v+j) || v[j].parent_index!=parent) continue;
        if (a==NONE || r->score[j]>r->score[a]) a=j;
    }
    if (a!=NONE) {
        for (unsigned j=0;j<f->count;j++) {
            if (j==a || !(r->keep&(1u<<j)) || !eye(v+j) ||
                v[j].parent_index!=parent || same_eye(v[a].box,v[j].box)) continue;
            if (c==NONE || r->score[j]>r->score[c]) c=j;
        }
    }
    if (b->track!=head->track_id || f->frame_id-b->frame>19)
        *b=(Bh02d){.epoch=b->epoch,.sequence=b->sequence,.track=head->track_id};
    b->frame=f->frame_id; b->time=f->timestamp_us;
    *out=(E7Pick){NONE,NONE};
    if (a==NONE) { b->timing=false; b->opposite=0; if (++b->age>18) b->side=0; }
    else if (c==NONE) {
        if (choose_single(b,h,center(v[a].box),head->box.x1-head->box.x0)) out->primary=(uint16_t)a;
    } else {
        BhPoint la=center(v[a].box),lc=center(v[c].box);
        if (la.x>lc.x || (la.x==lc.x && la.y>lc.y)) {
            unsigned tmp=a; a=c; c=tmp;
            BhPoint pt=la; la=lc; lc=pt;
        }
        choose_pair(b,h,la,lc,f->timestamp_us);
        *out=b->side==1 ? (E7Pick){(uint16_t)a,(uint16_t)c}:(E7Pick){(uint16_t)c,(uint16_t)a};
    }
    return E7_AF_OK;
}
const E7AfStrategyV0 bh02d={
    .api=E7_AF_API_V0,.bytes=sizeof(E7AfStrategyV0),.revision=E7_AF_REVISION,
    .context_bytes=sizeof(Bh02d),.capabilities=CAPS,.required=CAPS,.requested_min_eye_px=2,
    .on_activate=activate,.on_deactivate=deactivate,.on_input=input,.on_frame=frame,.pick=pick
};
