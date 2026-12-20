//! Original binary64 nearest-leader scan for the experimental lane lab.
//! Inactive rows have a zero membership mask.
// Native lab also compiles this file directly, outside Cargo's lint settings.
#![deny(unsafe_code)]

use std::cmp::Ordering;

#[repr(C)]
pub struct Row {
    x: f64,
    slot: i64,
    lanes: u64,
}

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

#[forbid(unsafe_code)]
fn nearest_index(rows: &[Row], own: usize, x: f64, lane: u64) -> isize {
    let mut best = None;
    for (index, row) in rows.iter().enumerate() {
        if index == own || row.lanes & lane == 0 {
            continue;
        }
        // As in Python, an unordered comparison is ineligible.
        if matches!(row.x.partial_cmp(&x), None | Some(Ordering::Less)) {
            continue;
        }
        // Match Python's ordering exactly. Only equal positions use the slot.
        if best.is_none_or(
            |previous: usize| match row.x.partial_cmp(&rows[previous].x) {
                Some(Ordering::Less) => true,
                Some(Ordering::Equal) => row.slot < rows[previous].slot,
                _ => false,
            },
        ) {
            best = Some(index);
        }
    }
    best.and_then(|index| isize::try_from(index).ok())
        .unwrap_or(-1)
}

#[cfg(test)]
mod tests {
    use super::{Row, nearest_index};

    fn leader(first: f64, second: f64) -> isize {
        let rows = [
            Row {
                x: 0.0,
                slot: 0,
                lanes: 2,
            },
            Row {
                x: first,
                slot: 7,
                lanes: 2,
            },
            Row {
                x: second,
                slot: 3,
                lanes: 2,
            },
        ];
        nearest_index(&rows, 0, 0.0, 2)
    }

    #[test]
    fn only_exact_ties_use_the_lower_slot() {
        assert_eq!(leader(1.0, 1.0), 2);
        assert_eq!(leader(0.0, -0.0), 2);
        assert_eq!(leader(1.0, 1.0_f64.next_up()), 1);
    }

    #[test]
    fn ignore_unordered_positions_and_vehicles_behind() {
        assert_eq!(leader(f64::NAN, -1.0), -1);
        assert_eq!(leader(f64::NAN, 1.0), 2);
    }
}
