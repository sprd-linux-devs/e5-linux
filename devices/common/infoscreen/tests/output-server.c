// SPDX-License-Identifier: MIT
/* Real libwayland server fixture: exercise the production client over a socket,
 * including compositor rejection, cancellation, disappearance and timeouts. */
#define _POSIX_C_SOURCE 200809L
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <wayland-server.h>
#include "wlr-output-management-server.h"

struct output { int enabled, mode, x, y, transform, scale; } outputs[2] = {
    {1, 1, 0, 0, 0, 256}, {1, 0, 320, 0, 0, 256},
};
struct mode { int output, index; } modes[2][2] = {{{0,0},{0,1}},{{1,0},{1,1}}};
struct head { int index; } heads[2] = {{0},{1}};
struct config { struct output state[2]; };
struct config_head { struct config *config; int index; };
static const char *directory;
static void state_file(void) {
    char name[512]; snprintf(name,sizeof(name),"%s/state",directory);
    FILE *f=fopen(name,"w");
    for(int i=0;i<2;i++) fprintf(f,"%d %d %d %d %d %d\n",outputs[i].enabled,outputs[i].mode,
        outputs[i].x,outputs[i].y,outputs[i].transform,outputs[i].scale);
    fclose(f);
}
static void control(char *out) {
    char name[512];snprintf(name,sizeof(name),"%s/control",directory);
    FILE *f=fopen(name,"r");out[0]=0;
    if(f){if(!fgets(out,32,f))out[0]=0;fclose(f);}
}
static void release(struct wl_client *c,struct wl_resource *r){(void)c;wl_resource_destroy(r);}
static void free_data(struct wl_resource *r){free(wl_resource_get_user_data(r));}
static void set_mode(struct wl_client *c,struct wl_resource *r,struct wl_resource *m){
    (void)c;struct config_head *h=wl_resource_get_user_data(r);
    struct mode *mode=wl_resource_get_user_data(m);h->config->state[h->index].mode=mode->index;
}
static void custom(struct wl_client *c,struct wl_resource *r,int32_t w,int32_t h,int32_t refresh){
    (void)c;(void)r;(void)w;(void)h;(void)refresh;abort();
}
static void position(struct wl_client *c,struct wl_resource *r,int32_t x,int32_t y){
    (void)c;struct config_head *h=wl_resource_get_user_data(r);h->config->state[h->index].x=x;h->config->state[h->index].y=y;
}
static void transform(struct wl_client *c,struct wl_resource *r,int32_t value){
    (void)c;struct config_head *h=wl_resource_get_user_data(r);h->config->state[h->index].transform=value;
}
static void scale(struct wl_client *c,struct wl_resource *r,wl_fixed_t value){
    (void)c;struct config_head *h=wl_resource_get_user_data(r);h->config->state[h->index].scale=value;
}
static const struct zwlr_output_configuration_head_v1_interface config_head_impl={
    .set_mode=set_mode,.set_custom_mode=custom,.set_position=position,.set_transform=transform,.set_scale=scale,
};
static void enable(struct wl_client *client,struct wl_resource *resource,uint32_t id,struct wl_resource *head){
    struct config *config=wl_resource_get_user_data(resource);struct head *h=wl_resource_get_user_data(head);
    struct config_head *data=calloc(1,sizeof(*data));data->config=config;data->index=h->index;
    config->state[h->index].enabled=1;
    struct wl_resource *r=wl_resource_create(client,&zwlr_output_configuration_head_v1_interface,1,id);
    wl_resource_set_implementation(r,&config_head_impl,data,free_data);
}
static void disable(struct wl_client *c,struct wl_resource *r,struct wl_resource *head){
    (void)c;struct config *config=wl_resource_get_user_data(r);struct head *h=wl_resource_get_user_data(head);
    config->state[h->index].enabled=0;
}
static void apply(struct wl_client *c,struct wl_resource *r){
    char action[32];control(action);
    if(!strncmp(action,"stall",5))return;
    if(!strncmp(action,"disconnect",10)){shutdown(wl_client_get_fd(c),SHUT_RDWR);return;}
    if(!strncmp(action,"fail",4)){zwlr_output_configuration_v1_send_failed(r);return;}
    if(!strncmp(action,"cancel",6)){zwlr_output_configuration_v1_send_cancelled(r);return;}
    struct config *config=wl_resource_get_user_data(r);memcpy(outputs,config->state,sizeof(outputs));
    char name[512];snprintf(name,sizeof(name),"%s/trace",directory);FILE *f=fopen(name,"a");
    fprintf(f,"%d %d\n",outputs[0].enabled,outputs[1].enabled);fclose(f);state_file();
    zwlr_output_configuration_v1_send_succeeded(r);
}
static const struct zwlr_output_configuration_v1_interface config_impl={
    .enable_head=enable,.disable_head=disable,.apply=apply,.test=apply,.destroy=release,
};
static void create_config(struct wl_client *c,struct wl_resource *r,uint32_t id,uint32_t serial){
    (void)r;(void)serial;struct config *config=calloc(1,sizeof(*config));
    memcpy(config->state,outputs,sizeof(outputs));
    struct wl_resource *resource=wl_resource_create(c,&zwlr_output_configuration_v1_interface,1,id);
    wl_resource_set_implementation(resource,&config_impl,config,free_data);
}
static const struct zwlr_output_manager_v1_interface manager_impl={.create_configuration=create_config,.stop=release};
static void bind_manager(struct wl_client *client,void *data,uint32_t version,uint32_t id){
    (void)data;(void)version;char action[32];control(action);
    struct wl_resource *manager=wl_resource_create(client,&zwlr_output_manager_v1_interface,1,id);
    wl_resource_set_implementation(manager,&manager_impl,NULL,NULL);
    for(int i=0;i<2;i++){
        struct wl_resource *head=wl_resource_create(client,&zwlr_output_head_v1_interface,1,0);
        wl_resource_set_implementation(head,NULL,&heads[i],NULL);
        zwlr_output_manager_v1_send_head(manager,head);
        zwlr_output_head_v1_send_name(head,i?"HDMI-A-1":(!strncmp(action,"no-panel",8)?"DP-1":"DSI-1"));
        zwlr_output_head_v1_send_description(head,"offline fixture");
        zwlr_output_head_v1_send_physical_size(head,60,100);
        struct wl_resource *current=NULL;
        for(int j=0;j<2;j++){
            struct wl_resource *mode=wl_resource_create(client,&zwlr_output_mode_v1_interface,1,0);
            wl_resource_set_implementation(mode,NULL,&modes[i][j],NULL);
            zwlr_output_head_v1_send_mode(head,mode);
            zwlr_output_mode_v1_send_size(mode,j?320:480,j?240:854);
            zwlr_output_mode_v1_send_refresh(mode,60000);
            if(!j)zwlr_output_mode_v1_send_preferred(mode);
            if(j==outputs[i].mode)current=mode;
        }
        zwlr_output_head_v1_send_enabled(head,outputs[i].enabled);
        if(outputs[i].enabled){
            zwlr_output_head_v1_send_current_mode(head,current);
            zwlr_output_head_v1_send_position(head,outputs[i].x,outputs[i].y);
            zwlr_output_head_v1_send_transform(head,outputs[i].transform);
            zwlr_output_head_v1_send_scale(head,outputs[i].scale);
        }
    }
    zwlr_output_manager_v1_send_done(manager,1);
}
int main(int argc,char **argv){
    if(argc!=2)return 2;
    directory=argv[1];
    struct wl_display *d=wl_display_create();
    wl_global_create(d,&zwlr_output_manager_v1_interface,1,NULL,bind_manager);
    if(wl_display_add_socket(d,"wayland-test")<0)return 1;
    state_file();puts("ready");fflush(stdout);wl_display_run(d);return 0;
}
