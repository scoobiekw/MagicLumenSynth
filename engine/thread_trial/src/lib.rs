//! TRIAL, never merged (tools/thread_trial.py; docs/research/rust-walk-trial.md, "A proposed cut for step 2"): a thread
//! that never asks for Python's interpreter draws a fixed plan of passes in a GL context of its own, which shares
//! the textures and programs of the context Python made, and notes when each frame began, was handed to the driver
//! and was finished by the card.
//!
//! Nothing is shown: the context's window is never made visible. Windows only.

use std::ffi::{c_char, c_void};
use std::sync::mpsc::{channel, Sender};
use std::sync::{Arc, Condvar, Mutex};
use std::thread::JoinHandle;

mod win;
use win::*;

const MOST_INPUTS: usize = 4;
const RING: usize = 64; // queries in flight: a frame the card hasn't finished that much later has no time
const LATE: f64 = 0.5; // of a period after it was due, as lumensynth/live.py counts

/// One pass: a full-screen triangle into `target`, reading `inputs`. All names are the sharing context's.
#[repr(C)]
#[derive(Clone, Copy)]
pub struct Pass {
    program: u32,
    target: u32,
    inputs: [u32; MOST_INPUTS],
    count: u32,
    time_at: i32,
}

/// A frame, in seconds of Windows' performance counter; `finished` is not a number where the card never said.
#[repr(C)]
#[derive(Clone, Copy)]
pub struct Row {
    due: f64,
    began: f64,
    submitted: f64,
    finished: f64,
    longest: f64,
    longest_at: f64,
}

/// What to play; of `fresh`, programs not drawn with here before, one more with every `every`th frame.
struct Order {
    fps: f64,
    frames: usize,
    fresh: Vec<Pass>,
    every: usize,
}

#[derive(Default)]
struct State {
    order: Option<Order>,
    rows: Vec<Row>,
    done: bool,
    stop: bool,
}

#[derive(Default)]
struct Shared {
    state: Mutex<State>,
    changed: Condvar,
}

struct Running {
    shared: Arc<Shared>,
    thread: JoinHandle<()>,
}

static RUNNING: Mutex<Option<Running>> = Mutex::new(None);

/// A window that is never shown, its device context and a GL context made for it, all owned by the thread that made it.
struct Own {
    window: Handle,
    dc: Handle,
    rc: Handle,
}

/// What the thread needs of the context it shares with, as whole numbers so that they can cross threads.
#[derive(Clone, Copy)]
struct Host {
    rc: usize,
    format: i32,
    create: CreateContext,
}

impl Own {
    unsafe fn new(host: &Host) -> Result<Own, String> {
        let name: Vec<u16> = "lumen_thread_trial\0".encode_utf16().collect();
        let class = WindowClass {
            style: CS_OWNDC,
            procedure: DefWindowProcW,
            class_extra: 0,
            window_extra: 0,
            instance: GetModuleHandleW(std::ptr::null()),
            icon: std::ptr::null_mut(),
            cursor: std::ptr::null_mut(),
            background: std::ptr::null_mut(),
            menu: std::ptr::null(),
            name: name.as_ptr(),
        };
        RegisterClassW(&class); // (0 where it is registered already: making the window says whether it is there)
        let none = std::ptr::null_mut();
        let window =
            CreateWindowExW(0, name.as_ptr(), name.as_ptr(), 0, 0, 0, 16, 16, none, none, class.instance, none);
        if window.is_null() {
            return Err(format!("no hidden window (error {})", GetLastError()));
        }
        let mut own = Own { window, dc: GetDC(window), rc: none };
        let mut format = PixelFormat([0; 40]);
        if DescribePixelFormat(own.dc, host.format, 40, &mut format) == 0
            || SetPixelFormat(own.dc, host.format, &format) == 0
        {
            return Err(format!("the host's pixel format doesn't fit (error {})", GetLastError()));
        }
        own.rc = (host.create)(own.dc, none, CORE_3_3.as_ptr());
        if own.rc.is_null() {
            return Err(format!("no GL context (error {})", GetLastError()));
        }
        Ok(own)
    }
}

impl Drop for Own {
    fn drop(&mut self) {
        unsafe {
            wglMakeCurrent(std::ptr::null_mut(), std::ptr::null_mut());
            if !self.rc.is_null() {
                wglDeleteContext(self.rc);
            }
            ReleaseDC(self.window, self.dc);
            DestroyWindow(self.window);
        }
    }
}

struct Drawing {
    gl: Gl,
    passes: Vec<Pass>,
    framebuffers: Vec<u32>,
    queries: Vec<u32>,
    timer: Handle,
}

impl Drawing {
    unsafe fn new(passes: Vec<Pass>, size: (i32, i32)) -> Result<Drawing, String> {
        let gl = Gl::load()?;
        let (mut framebuffers, mut queries, mut vertices) = (vec![0u32; passes.len()], vec![0u32; RING], 0u32);
        (gl.glGenVertexArrays)(1, &mut vertices);
        (gl.glBindVertexArray)(vertices);
        (gl.glGenQueries)(RING as i32, queries.as_mut_ptr());
        (gl.glGenFramebuffers)(passes.len() as i32, framebuffers.as_mut_ptr());
        for (pass, fbo) in passes.iter().zip(&framebuffers) {
            (gl.glBindFramebuffer)(GL_FRAMEBUFFER, *fbo);
            (gl.glFramebufferTexture2D)(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, pass.target, 0);
            let status = (gl.glCheckFramebufferStatus)(GL_FRAMEBUFFER);
            if status != GL_FRAMEBUFFER_COMPLETE {
                return Err(format!("a framebuffer over a shared texture isn't complete ({status:#x})"));
            }
        }
        glViewport(0, 0, size.0, size.1);
        glClearColor(0.0, 0.0, 0.0, 0.0);
        let timer = CreateWaitableTimerExW(std::ptr::null(), std::ptr::null(), TIMER_HIGH_RESOLUTION, TIMER_ALL_ACCESS);
        if timer.is_null() {
            return Err(format!("no high resolution timer (error {})", GetLastError()));
        }
        match glGetError() {
            0 => Ok(Drawing { gl, passes, framebuffers, queries, timer }),
            e => Err(format!("GL error {e:#x} while getting ready")),
        }
    }

    /// As live.run_live waits: asleep until 1.5 ms before, then looking at the clock.
    unsafe fn wait_until(&self, due: f64) {
        loop {
            let left = due - now();
            if left <= 0.0 {
                return;
            }
            if left > 0.002 {
                let hundred_ns = -((left - 0.0015) * 1e7) as i64; // (negative: from now)
                SetWaitableTimer(self.timer, &hundred_ns, 0, std::ptr::null(), std::ptr::null(), 0);
                WaitForSingleObject(self.timer, INFINITE);
            } else {
                std::hint::spin_loop();
            }
        }
    }

    /// Every pass once: (the longest any one took, which).
    unsafe fn draw(&self, time: f32) -> (f64, usize) {
        let (mut longest, mut which, mut at) = (0.0, 0, now());
        for (n, (pass, fbo)) in self.passes.iter().zip(&self.framebuffers).enumerate() {
            self.one(pass, *fbo, time);
            let after = now();
            if after - at > longest {
                (longest, which) = (after - at, n);
            }
            at = after;
        }
        (longest, which)
    }

    unsafe fn one(&self, pass: &Pass, fbo: u32, time: f32) {
        let gl = &self.gl;
        (gl.glUseProgram)(pass.program);
        (gl.glUniform1f)(pass.time_at, time);
        for (unit, texture) in (0..pass.count).zip(pass.inputs) {
            (gl.glActiveTexture)(GL_TEXTURE0 + unit);
            glBindTexture(GL_TEXTURE_2D, texture);
        }
        (gl.glBindFramebuffer)(GL_FRAMEBUFFER, fbo);
        glClear(GL_COLOR_BUFFER_BIT);
        glDrawArrays(GL_TRIANGLES, 0, 3);
    }

    /// GL's clock against Windows': what to add to the card's seconds, from the quickest of a few looks.
    unsafe fn clock(&self) -> f64 {
        let (mut best, mut offset) = (f64::MAX, 0.0);
        for _ in 0..8 {
            let (mut t, a) = (0i64, now());
            (self.gl.glGetInteger64v)(GL_TIMESTAMP, &mut t);
            let b = now();
            if b - a < best {
                (best, offset) = (b - a, (a + b) / 2.0 - t as f64 * 1e-9);
            }
        }
        offset
    }

    unsafe fn play(&self, order: &Order) -> Vec<Row> {
        let (fps, frames) = (order.fps, order.frames);
        let (gl, period, mut rows, mut read) = (&self.gl, 1.0 / fps, Vec::<Row>::with_capacity(frames), 0);
        let (mut fresh, mut aside) = (order.fresh.iter(), 0);
        if let Some(pass) = order.fresh.first() {
            (gl.glGenFramebuffers)(1, &mut aside);
            (gl.glBindFramebuffer)(GL_FRAMEBUFFER, aside);
            (gl.glFramebufferTexture2D)(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, pass.target, 0);
        }
        glFinish();
        let offset = self.clock();
        let mut due = now() + 0.05;
        for n in 0..frames {
            self.wait_until(due);
            let (began, was_due) = (now(), due);
            if began - due > LATE * period {
                due = began; // keep the pace from here rather than rushing
            }
            let time = (n as f64 / fps) as f32;
            if order.every > 0 && n % order.every == 0 {
                if let Some(pass) = fresh.next() {
                    self.one(pass, aside, time);
                }
            }
            let (mut longest, mut at) = self.draw(time);
            let flushing = now();
            (gl.glQueryCounter)(self.queries[n % RING], GL_TIMESTAMP);
            glFlush();
            let submitted = now();
            if submitted - flushing > longest {
                (longest, at) = (submitted - flushing, self.passes.len());
            }
            rows.push(Row { due: was_due, began, submitted, finished: f64::NAN, longest, longest_at: at as f64 });
            while read <= n {
                // (one whose query the next frame needs stays without a time)
                if !self.finished(read, offset, &mut rows) && n - read < RING - 1 {
                    break;
                }
                read += 1;
            }
            due += period;
        }
        glFinish();
        while read < frames {
            self.finished(read, offset, &mut rows);
            read += 1;
        }
        rows
    }

    /// Note when the card finished frame `n`, if it says so yet; never waits for it.
    unsafe fn finished(&self, n: usize, offset: f64, rows: &mut [Row]) -> bool {
        let (query, mut there, mut t) = (self.queries[n % RING], 0i32, 0u64);
        (self.gl.glGetQueryObjectiv)(query, GL_QUERY_RESULT_AVAILABLE, &mut there);
        if there != 0 {
            (self.gl.glGetQueryObjectui64v)(query, GL_QUERY_RESULT, &mut t);
            rows[n].finished = t as f64 * 1e-9 + offset;
        }
        there != 0
    }
}

/// The thread: its window and context, then whatever it is told to play, until told to stop.
fn work(
    host: Host,
    passes: Vec<Pass>,
    size: (i32, i32),
    shared: Arc<Shared>,
    made: Sender<Result<usize, String>>,
    go: std::sync::mpsc::Receiver<usize>,
    ready: Sender<Result<(), String>>,
) {
    unsafe {
        let mut own = match Own::new(&host) {
            Ok(own) => own,
            Err(e) => {
                let _ = made.send(Err(e));
                return;
            }
        };
        let _ = made.send(Ok(own.rc as usize));
        let Ok(rc) = go.recv() else { return }; // (the other side couldn't share with it)
        own.rc = rc as Handle;
        let drawing = if wglMakeCurrent(own.dc, own.rc) == 0 {
            Err(format!("the context can't be made current on the thread (error {})", GetLastError()))
        } else {
            Drawing::new(passes, size)
        };
        let drawing = match drawing {
            Ok(drawing) => drawing,
            Err(e) => {
                let _ = ready.send(Err(e));
                return;
            }
        };
        let games: Vec<u16> = "Games\0".encode_utf16().collect();
        let mut index = 0;
        let task = AvSetMmThreadCharacteristicsW(games.as_ptr(), &mut index); // as lumensynth/frame_timing.py
        let _ = ready.send(Ok(()));
        loop {
            let order = {
                let mut state = shared.state.lock().unwrap();
                loop {
                    if state.stop {
                        if !task.is_null() {
                            AvRevertMmThreadCharacteristics(task);
                        }
                        CloseHandle(drawing.timer);
                        return;
                    }
                    if let Some(order) = state.order.take() {
                        break order;
                    }
                    state = shared.changed.wait(state).unwrap();
                }
            };
            let rows = drawing.play(&order);
            let mut state = shared.state.lock().unwrap();
            (state.rows, state.done) = (rows, true);
        }
    }
}

unsafe fn start(passes: Vec<Pass>, size: (i32, i32)) -> Result<(i32, Running), String> {
    let (rc, dc) = (wglGetCurrentContext(), wglGetCurrentDC());
    if rc.is_null() || dc.is_null() {
        return Err("no GL context is current to share with".into());
    }
    let create = wglGetProcAddress(c"wglCreateContextAttribsARB".as_ptr());
    if create.is_null() {
        return Err("the driver has no wglCreateContextAttribsARB".into());
    }
    let create = std::mem::transmute::<*const c_void, CreateContext>(create);
    let host = Host { rc: rc as usize, format: GetPixelFormat(dc), create };
    let shared = Arc::new(Shared::default());
    let ((made, was_made), (go, goes), (ready, is_ready)) = (channel(), channel(), channel());
    let theirs = shared.clone();
    let thread = std::thread::Builder::new()
        .name("lumen-thread-trial".into())
        .spawn(move || work(host, passes, size, theirs, made, goes, ready))
        .map_err(|e| e.to_string())?;
    let gone = |_| "the thread ended early".to_string();
    let mut theirs = was_made.recv().map_err(gone)?? as Handle;
    let mut how = 1;
    if wglShareLists(host.rc as Handle, theirs) == 0 {
        // as lumensynth/ffgl_gl.py does it: shared as it is made
        let shares = (host.create)(dc, host.rc as Handle, CORE_3_3.as_ptr());
        if shares.is_null() {
            return Err(format!("the driver shares neither way (error {})", GetLastError()));
        }
        wglDeleteContext(theirs);
        (theirs, how) = (shares, 2);
    }
    go.send(theirs as usize).map_err(|_| "the thread ended early".to_string())?;
    is_ready.recv().map_err(gone)??;
    Ok((how, Running { shared, thread }))
}

/// With the context to share with current on the calling thread: start the thread. 1: shared by wglShareLists, 2: as it
/// was made, 0: not, and `said` has why (`room` bytes, ending in 0).
///
/// # Safety
/// `passes` points to `count` passes, `said` to `room` bytes.
#[no_mangle]
pub unsafe extern "C" fn lumen_thread_start(
    passes: *const Pass,
    count: usize,
    width: i32,
    height: i32,
    said: *mut c_char,
    room: usize,
) -> i32 {
    let passes = std::slice::from_raw_parts(passes, count).to_vec();
    let why = if passes.iter().any(|p| p.count as usize > MOST_INPUTS) {
        format!("a pass has more than {MOST_INPUTS} inputs")
    } else {
        match start(passes, (width, height)) {
            Ok((how, running)) => {
                *RUNNING.lock().unwrap() = Some(running);
                return how;
            }
            Err(e) => e,
        }
    };
    let bytes = why.as_bytes();
    let n = bytes.len().min(room.saturating_sub(1));
    std::ptr::copy_nonoverlapping(bytes.as_ptr().cast(), said, n);
    *said.add(n) = 0;
    0
}

/// Draw `frames` frames at `fps` from now on, and with every `every`th the next of the `count` passes of `fresh`, which
/// all have one target. Returns at once.
///
/// # Safety
/// `fresh` points to `count` passes.
#[no_mangle]
pub unsafe extern "C" fn lumen_thread_play(fps: f64, frames: usize, fresh: *const Pass, count: usize, every: usize) {
    let fresh = if count == 0 { Vec::new() } else { std::slice::from_raw_parts(fresh, count).to_vec() };
    if let Some(running) = &*RUNNING.lock().unwrap() {
        let mut state = running.shared.state.lock().unwrap();
        (state.order, state.done) = (Some(Order { fps, frames, fresh, every }), false);
        running.shared.changed.notify_all();
    }
}

/// Whether what it was told to play has been played (1) or not yet (0).
#[no_mangle]
pub extern "C" fn lumen_thread_done() -> i32 {
    let running = RUNNING.lock().unwrap();
    running.as_ref().map_or(1, |r| i32::from(r.shared.state.lock().unwrap().done || r.thread.is_finished()))
}

/// Copy up to `most` of the last play's frames to `rows`: how many there were.
///
/// # Safety
/// `rows` points to room for `most` rows.
#[no_mangle]
pub unsafe extern "C" fn lumen_thread_rows(rows: *mut Row, most: usize) -> usize {
    let running = RUNNING.lock().unwrap();
    let Some(running) = &*running else { return 0 };
    let state = running.shared.state.lock().unwrap();
    std::ptr::copy_nonoverlapping(state.rows.as_ptr(), rows, state.rows.len().min(most));
    state.rows.len()
}

/// End the thread and wait for it.
#[no_mangle]
pub extern "C" fn lumen_thread_stop() {
    if let Some(running) = RUNNING.lock().unwrap().take() {
        running.shared.state.lock().unwrap().stop = true;
        running.shared.changed.notify_all();
        let _ = running.thread.join();
    }
}
