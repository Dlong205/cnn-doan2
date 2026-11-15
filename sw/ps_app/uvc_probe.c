#include <fcntl.h>
#include <linux/usbdevice_fs.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/ioctl.h>
#include <unistd.h>
static uint32_t le32(const unsigned char *p) { return p[0]|p[1]<<8|p[2]<<16|p[3]<<24; }
int main(int argc,char **argv) {
  const char *path=argc>1?argv[1]:"/dev/bus/usb/001/004";
  int fd=open(path,O_RDWR); if(fd<0){perror(path);return 1;}
  int intf=1;
  if(ioctl(fd,USBDEVFS_CLAIMINTERFACE,&intf)<0){perror("claim interface");return 1;}
  for(int selector=1;selector<=2;selector++) for(int req=0x81;req<=0x87;req++) {
    if(req!=0x81 && req!=0x82 && req!=0x83 && req!=0x87) continue;
    unsigned char b[48]={0};
    struct usbdevfs_ctrltransfer c={.bRequestType=0xa1,.bRequest=req,
      .wValue=selector<<8,.wIndex=1,.wLength=48,.timeout=1000,.data=b};
    int n=ioctl(fd,USBDEVFS_CONTROL,&c);
    if(n<0){perror("control");continue;}
    printf("selector=%d request=0x%x n=%d format=%u frame=%u interval=%u maxframe=%u maxpayload=%u\n",
      selector,req,n,b[2],b[3],le32(b+4),le32(b+18),le32(b+22));
  }
  ioctl(fd,USBDEVFS_RELEASEINTERFACE,&intf);
  close(fd); return 0;
}
