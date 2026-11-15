/* Read 640x480 BGR frames from stdin, run three ROI tensors on the PL CNN,
 * and paint a 320x240 RGB565 framebuffer in PL BRAM for HDMI output. */
#include <errno.h>
#include <fcntl.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <time.h>
#include <unistd.h>

#define FW 640
#define FH 480
#define DW 320
#define DH 240
#define FRAME_BYTES (FW*FH*3)
#define CNN_BASE 0x40000000UL
#define VIDEO_BASE 0x40080000UL
#define STATUS_WORD (0x404/4)
#define CTRL_WORD (0x400/4)
#define LABEL_WORD (0x408/4)
#define SCORE0_WORD (0x40c/4)
#define SCORE1_WORD (0x410/4)

typedef struct { const char *name; int x,y,w,h; int label,score0,score1; } Roi;
static Roi rois[3] = {{"R1",257,161,92,66,0,0,0},
                       {"R3",403,299,38,50,0,0,0},
                       {"R5",375,119,85,31,0,0,0}};
static uint8_t frame[FRAME_BYTES];
static uint32_t pixels[DW*DH];

static void fatal(const char *what) { perror(what); exit(1); }
static int read_frame(void) {
    size_t done=0;
    while (done<sizeof frame) {
        ssize_t n=read(STDIN_FILENO,frame+done,sizeof frame-done);
        if (n<0 && errno==EINTR) continue;
        if (n<=0) return 0;
        done+=(size_t)n;
    }
    return 1;
}

/* cv2 BGR2GRAY followed by INTER_AREA downsampling to 32x32. */
static void make_tensor(const Roi *r, uint8_t out[1024]) {
    for (int oy=0;oy<32;oy++) for (int ox=0;ox<32;ox++) {
        double x0=(double)ox*r->w/32, x1=(double)(ox+1)*r->w/32;
        double y0=(double)oy*r->h/32, y1=(double)(oy+1)*r->h/32;
        double sum=0;
        for (int iy=(int)y0;iy<(int)ceil(y1);iy++) {
            double wy=fmin(y1,iy+1)-fmax(y0,iy);
            if (wy<=0) continue;
            for (int ix=(int)x0;ix<(int)ceil(x1);ix++) {
                double wx=fmin(x1,ix+1)-fmax(x0,ix);
                if (wx<=0) continue;
                const uint8_t *p=&frame[((r->y+iy)*FW+r->x+ix)*3];
                int gray=(p[0]*1868+p[1]*9617+p[2]*4899+8192)>>14;
                sum+=wx*wy*gray;
            }
        }
        int v=(int)lrint(sum*1024.0/(r->w*r->h));
        out[oy*32+ox]=(uint8_t)(v<0?0:v>255?255:v);
    }
}

static void infer(volatile uint32_t *cnn, Roi *r) {
    uint8_t tensor[1024];
    make_tensor(r,tensor);
    cnn[CTRL_WORD]=0;
    cnn[STATUS_WORD]=0;
    for (int w=0;w<256;w++)
        cnn[w]=(uint32_t)tensor[w*4] | ((uint32_t)tensor[w*4+1]<<8)
             | ((uint32_t)tensor[w*4+2]<<16) | ((uint32_t)tensor[w*4+3]<<24);
    cnn[CTRL_WORD]=1;
    int timeout=10000000;
    while (!(cnn[STATUS_WORD]&1) && --timeout) { }
    if (!timeout) { fprintf(stderr,"CNN timeout for %s\n",r->name); exit(1); }
    r->label=cnn[LABEL_WORD]&255;
    r->score0=(int32_t)cnn[SCORE0_WORD];
    r->score1=(int32_t)cnn[SCORE1_WORD];
}

static void box(int x,int y,int w,int h,uint32_t color) {
    for (int j=y;j<y+h;j++) for (int i=x;i<x+w;i++)
        if (i>=0 && i<DW && j>=0 && j<DH &&
            (i<x+2 || i>=x+w-2 || j<y+2 || j>=y+h-2)) pixels[j*DW+i]=color;
}
static const uint8_t *glyph(char c) {
    static const uint8_t R[7]={30,17,17,30,20,18,17};
    static const uint8_t O[7]={14,17,17,17,17,17,14};
    static const uint8_t K[7]={17,18,20,24,20,18,17};
    static const uint8_t M[7]={17,27,21,21,17,17,17};
    static const uint8_t I[7]={31,4,4,4,4,4,31};
    static const uint8_t S[7]={15,16,16,14,1,1,30};
    static const uint8_t one[7]={4,12,4,4,4,4,14};
    static const uint8_t three[7]={30,1,1,14,1,1,30};
    static const uint8_t five[7]={31,16,16,30,1,1,30};
    switch(c){case 'R':return R;case 'O':return O;case 'K':return K;
      case 'M':return M;case 'I':return I;case 'S':return S;
      case '1':return one;case '3':return three;case '5':return five;
      default:return NULL;}
}
static void marker(int x,int y,const Roi *r,uint32_t color) {
    const char *state=r->label?"MISS":"OK";
    char caption[12]; snprintf(caption,sizeof caption,"%s %s",r->name,state);
    int len=(int)strlen(caption), width=len*6+2;
    for (int j=y-11;j<y-1;j++) for (int i=x;i<x+width;i++)
        if (i>=0 && i<DW && j>=0 && j<DH) pixels[j*DW+i]=color;
    for (int k=0;k<len;k++) {
        const uint8_t *g=glyph(caption[k]);
        if (!g) continue;
        for (int row=0;row<7;row++) for (int col=0;col<5;col++)
            if ((g[row]>>(4-col))&1) {
                int xx=x+2+k*6+col, yy=y-10+row;
                if(xx>=0 && xx<DW && yy>=0 && yy<DH) pixels[yy*DW+xx]=0xffffff;
            }
    }
}
static void draw_frame(void) {
    for (int y=0;y<DH;y++) for (int x=0;x<DW;x++) {
        const uint8_t *p=&frame[((y*2)*FW+x*2)*3];
        pixels[y*DW+x]=((uint32_t)p[2]<<16)|((uint32_t)p[1]<<8)|p[0];
    }
    for (int k=0;k<3;k++) {
        Roi *r=&rois[k];
        uint32_t c=r->label?0xff2020:0x20ff20;
        int x=r->x/2,y=r->y/2,w=(r->w+1)/2,h=(r->h+1)/2;
        box(x,y,w,h,c); marker(x,y,r,c);
    }
}
int main(void) {
    int fd=open("/dev/mem",O_RDWR|O_SYNC);
    if (fd<0) fatal("/dev/mem");
    volatile uint32_t *cnn=mmap(NULL,0x10000,PROT_READ|PROT_WRITE,MAP_SHARED,fd,CNN_BASE);
    volatile uint32_t *video=mmap(NULL,0x80000,PROT_READ|PROT_WRITE,MAP_SHARED,fd,VIDEO_BASE);
    if (cnn==MAP_FAILED || video==MAP_FAILED) fatal("mmap");
    close(fd);
    unsigned long frame_no=0;
    while (read_frame()) {
        for (int k=0;k<3;k++) infer(cnn,&rois[k]);
        draw_frame();
        for (int i=0;i<DW*DH/2;i++) {
            uint32_t a=pixels[i*2], b=pixels[i*2+1];
            uint32_t lo=((a>>8)&0xf800)|((a>>5)&0x07e0)|((a>>3)&0x001f);
            uint32_t hi=((b>>8)&0xf800)|((b>>5)&0x07e0)|((b>>3)&0x001f);
            video[i]=lo|(hi<<16);
        }
        fprintf(stderr,"frame=%lu R1=%s(%d,%d) R3=%s(%d,%d) R5=%s(%d,%d)\n",
                ++frame_no,rois[0].label?"MISSING":"PRESENT",rois[0].score0,rois[0].score1,
                rois[1].label?"MISSING":"PRESENT",rois[1].score0,rois[1].score1,
                rois[2].label?"MISSING":"PRESENT",rois[2].score0,rois[2].score1);
    }
    return 0;
}
