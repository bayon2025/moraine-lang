/* Minimal Linux public opaque C interfaces; actual installed shared libraries
 * provide shaping/rasterization. No foreign engine code/headers bundled. */
#ifndef MORAINE_DESKTOPTEXT_ABI_H
#define MORAINE_DESKTOPTEXT_ABI_H
#include <stdint.h>
typedef struct _cairo cairo_t;
typedef struct _cairo_surface cairo_surface_t;
typedef struct _PangoFontMap PangoFontMap;
typedef struct _PangoContext PangoContext;
typedef struct _PangoLayout PangoLayout;
typedef struct _PangoFontDescription PangoFontDescription;
typedef struct _FcConfig FcConfig;
FcConfig *FcConfigCreate(void);
void FcConfigDestroy(FcConfig*);
int FcConfigAppFontAddFile(FcConfig*,const unsigned char*);
int FcConfigParseAndLoad(FcConfig*,const unsigned char*,int);
int FcConfigBuildFonts(FcConfig*);
int FcConfigSetRescanInterval(FcConfig*,int);
PangoFontMap *pango_cairo_font_map_new(void);
void pango_fc_font_map_set_config(void*,FcConfig*);
PangoContext *pango_font_map_create_context(PangoFontMap*);
PangoLayout *pango_layout_new(PangoContext*);
PangoFontDescription *pango_font_description_from_string(const char*);
void pango_font_description_set_absolute_size(PangoFontDescription*,double);
void pango_font_description_free(PangoFontDescription*);
void pango_layout_set_font_description(PangoLayout*,const PangoFontDescription*);
void pango_layout_set_text(PangoLayout*,const char*,int);
void pango_layout_set_width(PangoLayout*,int);
void pango_layout_set_wrap(PangoLayout*,int);
void pango_layout_get_pixel_size(PangoLayout*,int*,int*);
int pango_layout_get_line_count(PangoLayout*);
int pango_layout_get_unknown_glyphs_count(PangoLayout*);
void pango_cairo_update_layout(cairo_t*,PangoLayout*);
void pango_cairo_show_layout(cairo_t*,PangoLayout*);
void g_object_unref(void*);
cairo_surface_t *cairo_image_surface_create(int,int,int);
int cairo_surface_status(cairo_surface_t*);
void cairo_surface_destroy(cairo_surface_t*);
void cairo_surface_flush(cairo_surface_t*);
unsigned char *cairo_image_surface_get_data(cairo_surface_t*);
int cairo_image_surface_get_stride(cairo_surface_t*);
cairo_t *cairo_create(cairo_surface_t*);
int cairo_status(cairo_t*);
void cairo_destroy(cairo_t*);
void cairo_set_source_rgba(cairo_t*,double,double,double,double);
void cairo_move_to(cairo_t*,double,double);
#endif
