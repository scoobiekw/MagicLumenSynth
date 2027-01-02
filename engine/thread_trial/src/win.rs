//! What the trial calls of Windows and of OpenGL, declared by hand: a throwaway needs no crate for this few.
#![allow(non_snake_case)]

use std::ffi::{c_char, c_void};
use std::sync::OnceLock;

pub type Handle = *mut c_void;
pub type CreateContext = unsafe extern "system" fn(Handle, Handle, *const i32) -> Handle;

pub const CS_OWNDC: u32 = 0x20;
pub const INFINITE: u32 = u32::MAX;
pub const TIMER_HIGH_RESOLUTION: u32 = 2;
pub const TIMER_ALL_ACCESS: u32 = 0x1F_0003;
/// WGL_CONTEXT_MAJOR_VERSION_ARB 3, MINOR 3, PROFILE_MASK core
pub const CORE_3_3: [i32; 7] = [0x2091, 3, 0x2092, 3, 0x9126, 1, 0];

pub const GL_TRIANGLES: u32 = 4;
pub const GL_TEXTURE_2D: u32 = 0x0DE1;
pub const GL_COLOR_BUFFER_BIT: u32 = 0x4000;
pub const GL_TEXTURE0: u32 = 0x84C0;
pub const GL_QUERY_RESULT: u32 = 0x8866;
pub const GL_QUERY_RESULT_AVAILABLE: u32 = 0x8867;
pub const GL_FRAMEBUFFER_COMPLETE: u32 = 0x8CD5;
pub const GL_COLOR_ATTACHMENT0: u32 = 0x8CE0;
pub const GL_FRAMEBUFFER: u32 = 0x8D40;
pub const GL_TIMESTAMP: u32 = 0x8E28;

/// PIXELFORMATDESCRIPTOR, only ever handed from one call to the next.
#[repr(C, align(4))]
pub struct PixelFormat(pub [u8; 40]);

/// WNDCLASSW
#[repr(C)]
pub struct WindowClass {
    pub style: u32,
    pub procedure: unsafe extern "system" fn(Handle, u32, usize, isize) -> isize,
    pub class_extra: i32,
    pub window_extra: i32,
    pub instance: Handle,
    pub icon: Handle,
    pub cursor: Handle,
    pub background: Handle,
    pub menu: *const u16,
    pub name: *const u16,
}

#[link(name = "user32")]
extern "system" {
    pub fn RegisterClassW(class: *const WindowClass) -> u16;
    pub fn CreateWindowExW(
        ex_style: u32,
        class: *const u16,
        title: *const u16,
        style: u32,
        x: i32,
        y: i32,
        width: i32,
        height: i32,
        parent: Handle,
        menu: Handle,
        instance: Handle,
        param: Handle,
    ) -> Handle;
    pub fn DefWindowProcW(window: Handle, message: u32, w: usize, l: isize) -> isize;
    pub fn DestroyWindow(window: Handle) -> i32;
    pub fn GetDC(window: Handle) -> Handle;
    pub fn ReleaseDC(window: Handle, dc: Handle) -> i32;
}

#[link(name = "gdi32")]
extern "system" {
    pub fn GetPixelFormat(dc: Handle) -> i32;
    pub fn DescribePixelFormat(dc: Handle, format: i32, bytes: u32, into: *mut PixelFormat) -> i32;
    pub fn SetPixelFormat(dc: Handle, format: i32, described: *const PixelFormat) -> i32;
}

#[link(name = "kernel32")]
extern "system" {
    pub fn GetLastError() -> u32;
    pub fn GetModuleHandleW(name: *const u16) -> Handle;
    fn QueryPerformanceCounter(into: *mut i64) -> i32;
    fn QueryPerformanceFrequency(into: *mut i64) -> i32;
    pub fn CreateWaitableTimerExW(security: *const c_void, name: *const u16, flags: u32, access: u32) -> Handle;
    pub fn SetWaitableTimer(
        timer: Handle,
        due: *const i64,
        period: i32,
        routine: *const c_void,
        argument: *const c_void,
        resume: i32,
    ) -> i32;
    pub fn WaitForSingleObject(what: Handle, milliseconds: u32) -> u32;
    pub fn CloseHandle(what: Handle) -> i32;
}

#[link(name = "avrt")]
extern "system" {
    pub fn AvSetMmThreadCharacteristicsW(task: *const u16, index: *mut u32) -> Handle;
    pub fn AvRevertMmThreadCharacteristics(task: Handle) -> i32;
}

#[link(name = "opengl32")]
extern "system" {
    pub fn wglGetCurrentContext() -> Handle;
    pub fn wglGetCurrentDC() -> Handle;
    pub fn wglMakeCurrent(dc: Handle, rc: Handle) -> i32;
    pub fn wglDeleteContext(rc: Handle) -> i32;
    pub fn wglShareLists(rc: Handle, with: Handle) -> i32;
    pub fn wglGetProcAddress(name: *const c_char) -> *const c_void;
    pub fn glBindTexture(target: u32, texture: u32);
    pub fn glClear(mask: u32);
    pub fn glClearColor(r: f32, g: f32, b: f32, a: f32);
    pub fn glDrawArrays(mode: u32, first: i32, count: i32);
    pub fn glFinish();
    pub fn glFlush();
    pub fn glGetError() -> u32;
    pub fn glViewport(x: i32, y: i32, width: i32, height: i32);
}

/// Seconds of Windows' performance counter.
pub fn now() -> f64 {
    static PER_SECOND: OnceLock<f64> = OnceLock::new();
    let per_second = *PER_SECOND.get_or_init(|| {
        let mut f = 0;
        unsafe { QueryPerformanceFrequency(&mut f) };
        f as f64
    });
    let mut t = 0;
    unsafe { QueryPerformanceCounter(&mut t) };
    t as f64 / per_second
}

macro_rules! gl {
    ($($name:ident($($kind:ty),*) $(-> $gives:ty)?;)*) => {
        /// The functions newer than GL 1.1, of the context current when loaded.
        pub struct Gl { $(pub $name: unsafe extern "system" fn($($kind),*) $(-> $gives)?,)* }
        impl Gl {
            pub unsafe fn load() -> Result<Gl, String> {
                Ok(Gl { $($name: {
                    let found = wglGetProcAddress(concat!(stringify!($name), "\0").as_ptr().cast());
                    if found.is_null() {
                        return Err(concat!("the driver has no ", stringify!($name)).into());
                    }
                    std::mem::transmute::<*const c_void, unsafe extern "system" fn($($kind),*) $(-> $gives)?>(found)
                },)* })
            }
        }
    };
}

gl! {
    glActiveTexture(u32);
    glUseProgram(u32);
    glUniform1f(i32, f32);
    glGenVertexArrays(i32, *mut u32);
    glBindVertexArray(u32);
    glGenFramebuffers(i32, *mut u32);
    glBindFramebuffer(u32, u32);
    glFramebufferTexture2D(u32, u32, u32, u32, i32);
    glCheckFramebufferStatus(u32) -> u32;
    glGenQueries(i32, *mut u32);
    glQueryCounter(u32, u32);
    glGetQueryObjectiv(u32, u32, *mut i32);
    glGetQueryObjectui64v(u32, u32, *mut u64);
    glGetInteger64v(u32, *mut i64);
}
