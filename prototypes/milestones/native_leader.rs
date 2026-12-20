//! Original binary64 nearest-leader scan for the experimental lane lab.
//! ABI: rows points to count initialized Row values, valid for this call;
//! caller exclusively owns storage and must not mutate it during a call.
//! Return the row index or -1. Inactive rows have a zero membership mask.
#[repr(C)]
pub struct Row {
    x: f64,
    slot: i64,
    lanes: u64,
}

/// Scan current positions and reservations without rounding or fast math.
/// # Safety
/// rows must satisfy the module's pointer, length and exclusive-access contract.
#[unsafe(no_mangle)]
pub unsafe extern "C" fn nearest(
    rows: *const Row,
    count: usize,
    own: usize,
    x: f64,
    lane: u64,
) -> isize {
    let rows = unsafe { std::slice::from_raw_parts(rows, count) };
    let mut best = None;
    for (index, row) in rows.iter().enumerate() {
        if index == own || row.lanes & lane == 0 {
            continue;
        }
        // As in Python, an unordered comparison is ineligible.
        if matches!(row.x.partial_cmp(&x), None | Some(std::cmp::Ordering::Less)) {
            continue;
        }
        if best.is_none_or(|previous: usize| {
            row.x < rows[previous].x
                || (row.x == rows[previous].x && row.slot < rows[previous].slot)
        }) {
            best = Some(index);
        }
    }
    best.map_or(-1, |index| index as isize)
}
