/* Narrow SDL2 public ABI declarations for Linux hosts with only the SDL2
 * runtime installed. macOS uses its actual SDL2 development headers. */
#ifndef MORAINE_DESKTOP_ABI_H
#define MORAINE_DESKTOP_ABI_H
#include <stdint.h>
#if defined(__APPLE__)
#include <SDL.h>
#else
typedef uint8_t Uint8;
typedef uint16_t Uint16;
typedef uint32_t Uint32;
typedef int32_t Sint32;
typedef struct SDL_Window SDL_Window;
typedef struct SDL_Renderer SDL_Renderer;
typedef struct SDL_Texture SDL_Texture;
typedef struct SDL_Rect {int x,y,w,h;} SDL_Rect;
typedef struct SDL_version {Uint8 major,minor,patch;} SDL_version;
typedef struct SDL_Keysym {int32_t scancode,sym; Uint16 mod; Uint32 unused;} SDL_Keysym;
typedef struct SDL_WindowEvent {Uint32 type,timestamp,windowID; Uint8 event,padding1,padding2,padding3; Sint32 data1,data2;} SDL_WindowEvent;
typedef struct SDL_KeyboardEvent {Uint32 type,timestamp,windowID; Uint8 state,repeat,padding2,padding3; SDL_Keysym keysym;} SDL_KeyboardEvent;
typedef struct SDL_TextInputEvent {Uint32 type,timestamp,windowID; char text[32];} SDL_TextInputEvent;
typedef struct SDL_MouseButtonEvent {Uint32 type,timestamp,windowID,which; Uint8 button,state,clicks,padding1; Sint32 x,y;} SDL_MouseButtonEvent;
typedef struct SDL_MouseMotionEvent {Uint32 type,timestamp,windowID,which,state; Sint32 x,y,xrel,yrel;} SDL_MouseMotionEvent;
typedef union SDL_Event {Uint32 type; SDL_WindowEvent window; SDL_KeyboardEvent key; SDL_TextInputEvent text; SDL_MouseButtonEvent button; SDL_MouseMotionEvent motion; uint64_t align; Uint8 padding[56];} SDL_Event;
#define SDL_INIT_VIDEO 0x20u
#define SDL_WINDOW_SHOWN 4u
#define SDL_WINDOW_HIDDEN 8u
#define SDL_WINDOWPOS_UNDEFINED 0x1fff0000u
#define SDL_RENDERER_SOFTWARE 1u
#define SDL_TEXTUREACCESS_STATIC 0
#define SDL_BLENDMODE_BLEND 1
#define SDL_QUIT 0x100u
#define SDL_WINDOWEVENT 0x200u
#define SDL_WINDOWEVENT_EXPOSED 3u
#define SDL_WINDOWEVENT_FOCUS_LOST 13u
#define SDL_MOUSEMOTION 0x400u
#define SDL_WINDOWEVENT_CLOSE 14u
#define SDL_KEYDOWN 0x300u
#define SDL_KEYUP 0x301u
#define SDL_TEXTINPUT 0x303u
#define SDL_MOUSEBUTTONDOWN 0x401u
#define SDL_MOUSEBUTTONUP 0x402u
#define SDL_PIXELFORMAT_RGBA8888 0x16462004u
void SDL_GetVersion(SDL_version*);
Uint32 SDL_WasInit(Uint32);
int SDL_InitSubSystem(Uint32);
void SDL_QuitSubSystem(Uint32);
SDL_Window *SDL_CreateWindow(const char*,int,int,int,int,Uint32);
void SDL_DestroyWindow(SDL_Window*);
Uint32 SDL_GetWindowID(SDL_Window*);
SDL_Renderer *SDL_CreateRenderer(SDL_Window*,int,Uint32);
void SDL_DestroyRenderer(SDL_Renderer*);
int SDL_GetRendererOutputSize(SDL_Renderer*,int*,int*);
int SDL_SetRenderDrawColor(SDL_Renderer*,Uint8,Uint8,Uint8,Uint8);
int SDL_RenderClear(SDL_Renderer*);
int SDL_RenderFillRect(SDL_Renderer*,const SDL_Rect*);
void SDL_RenderPresent(SDL_Renderer*);
SDL_Texture *SDL_CreateTexture(SDL_Renderer*,Uint32,int,int,int);
void SDL_DestroyTexture(SDL_Texture*);
int SDL_UpdateTexture(SDL_Texture*,const SDL_Rect*,const void*,int);
int SDL_SetTextureBlendMode(SDL_Texture*,int);
int SDL_RenderCopy(SDL_Renderer*,SDL_Texture*,const SDL_Rect*,const SDL_Rect*);
int SDL_RenderReadPixels(SDL_Renderer*,const SDL_Rect*,Uint32,void*,int);
int SDL_WaitEventTimeout(SDL_Event*,int);
int SDL_PollEvent(SDL_Event*);
int SDL_PushEvent(SDL_Event*);
Uint8 SDL_EventState(Uint32,int);
void SDL_FlushEvent(Uint32);
void SDL_StartTextInput(void);
void SDL_StopTextInput(void);
#endif
#include <stddef.h>
_Static_assert(sizeof(SDL_Event)==56,"SDL2 event ABI");
_Static_assert(offsetof(SDL_KeyboardEvent,keysym)==16,"SDL2 keyboard ABI");
_Static_assert(offsetof(SDL_MouseButtonEvent,x)==20,"SDL2 button ABI");
_Static_assert(offsetof(SDL_TextInputEvent,text)==12,"SDL2 text ABI");
#endif
