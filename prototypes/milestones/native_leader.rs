//! Original binary64 nearest-leader scan for the experimental lane lab.
//! Inactive rows have a zero membership mask.
// Native lab also compiles this file directly, outside Cargo's lint settings.
#![deny(unsafe_code)]

#[path = "../../crates/traffic-case/src/leader.rs"]
mod leader;

use leader::{Row, nearest_index};

/// Return the nearest eligible row index, or -1 if the lane is clear.
///
/// # Safety
/// `rows` must be non-null and aligned even when `count` is zero. It must
/// point to `count` initialized rows in one allocation of at most
/// `isize::MAX` bytes. Keep that memory alive and unmodified for this call.
#[expect(
    unsafe_code,
    reason = "Only the Python ABI adapter may borrow a foreign row buffer"
)]
#[unsafe(no_mangle)]
pub unsafe extern "C" fn nearest(
    rows: *const Row,
    count: usize,
    own: usize,
    x: f64,
    lane: u64,
) -> isize {
    // SAFETY: The caller guarantees the contiguous, initialized range above.
    // This shared slice stays inside the call and never outlives the buffer.
    let rows = unsafe { std::slice::from_raw_parts(rows, count) };
    nearest_index(rows, own, x, lane)
}
