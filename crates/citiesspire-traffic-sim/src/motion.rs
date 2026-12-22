//! Shared longitudinal motion at twelve steps per simulated second.
// Positions in mm, speed in mm per 1/12 s, acceleration in mm per step².
pub const CAR_SPEED: i32 = 1_429;
const TRUCK_SPEED: i32 = 1_250;
pub const BRAKE: i32 = 38;
pub const GAP: i32 = 2_000;
// A slow follower brakes to a stop once it has less room than this.
pub(crate) const CREEP: i32 = 800;

pub const fn length(truck: bool) -> i32 {
    if truck { 12_000 } else { 4_500 }
}

pub fn top_speed(truck: bool) -> i32 {
    if truck { TRUCK_SPEED } else { CAR_SPEED }
}

// Include the proposed move before any future braking. The sum of positive
// speeds v, v - BRAKE, ... is the exact stop distance against a fixed wall.
pub const fn stop_distance(v: i32) -> i32 {
    let steps = (v + BRAKE - 1) / BRAKE;
    steps * v - BRAKE * steps * (steps - 1) / 2
}

// Invert this monotone function once. Only the final 28 m or so of clear
// road matter even at the car speed limit.
const LIMIT: usize = stop_distance(CAR_SPEED).cast_unsigned() as usize;
static SAFE_SPEED: [i32; LIMIT] = {
    let mut table = [0; LIMIT];
    let mut room = 0;
    let mut v = 0;
    while room < LIMIT {
        if stop_distance(v + 1).cast_unsigned() as usize <= room {
            v += 1;
        }
        table[room] = v;
        room += 1;
    }
    table
};

/// Maximum supported speed for the given clearance in mm. No positive
/// clearance means no movement, even if the reported gap is negative.
pub fn safe_speed(room: i32) -> i32 {
    if room <= 0 {
        return 0;
    }
    SAFE_SPEED
        .get(room.cast_unsigned() as usize)
        .copied()
        .unwrap_or(CAR_SPEED)
}

/// Movement shared by fixed peak lanes and the gateway network.
/// The caller supplies a valid previous speed and enough clearance for
/// bounded braking. The road model checks these invariants at admission.
pub fn next_speed(old: i32, truck: bool, room: i32, following: bool) -> i32 {
    let accel = if truck { 10 } else { 18 };
    // Allow a stopped queue to open up before starting. Use a smaller
    // threshold on approach so a released vehicle can accelerate.
    // The first vehicle instead eases right up to the terminal meter.
    let speed = if following && old == 0 && room < 2_000 {
        0
    } else if following && room < CREEP && old <= 200 {
        (old - BRAKE).max(0)
    } else {
        top_speed(truck).min(old + accel).min(safe_speed(room))
    };
    debug_assert!(speed >= old - BRAKE && stop_distance(speed) <= room);
    speed
}
