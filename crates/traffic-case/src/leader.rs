//! Safe binary64 nearest-leader scan shared by native clients.
//! Inactive rows have a zero membership mask.
#![forbid(unsafe_code)]

use std::cmp::Ordering;

#[repr(C)]
pub struct Row {
    pub x: f64,
    pub slot: i64,
    pub lanes: u64,
}

#[forbid(unsafe_code)]
pub fn nearest_index(rows: &[Row], own: usize, x: f64, lane: u64) -> isize {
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
