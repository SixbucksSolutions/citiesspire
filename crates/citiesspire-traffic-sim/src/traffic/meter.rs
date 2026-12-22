//! A service rate shared by every lane that passes one gate.

/// Lets vehicles through at a steady hourly rate. A truck uses twice the
/// service of a car.
#[derive(Clone, Debug)]
pub struct Meter {
    rate: u64,
    next: u64,
}

impl Meter {
    /// `rate` is in cars per hour, up to one per movement.
    pub fn new(rate: u64) -> Result<Self, String> {
        if !(1..=3_600 * 12).contains(&rate) {
            return Err(format!("A gate cannot serve {rate} cars per hour"));
        }
        Ok(Self { rate, next: 0 })
    }

    pub fn open(&self, step: u64) -> bool {
        step * self.rate >= self.next
    }

    pub fn serve(&mut self, step: u64, truck: bool) {
        let now = step * self.rate;
        debug_assert!(self.next <= now);
        // Carry only the fractional overshoot from rounding a service
        // instant up to the next step. Idle time cannot bank extra grants.
        if now - self.next >= self.rate {
            self.next = now;
        }
        self.next += 3_600 * 12 * if truck { 2 } else { 1 };
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn service_carries_fractions_but_never_idle_credit() -> Result<(), String> {
        for rate in [6_500, 7_500, 10_800, 12_000] {
            let mut meter = Meter::new(rate)?;
            let mut units = 0_u64;
            for i in 0..1_000 {
                let due = 1_000 + (units * 43_200).div_ceil(rate);
                if i != 0 {
                    assert!(!meter.open(due - 1));
                }
                assert!(meter.open(due));
                let truck = i % 7 == 0;
                meter.serve(due, truck);
                units += if truck { 2 } else { 1 };
            }
            meter.serve(50_000, false);
            assert!(!meter.open(50_001));
        }
        assert!(Meter::new(0).is_err() && Meter::new(43_201).is_err());
        Ok(())
    }
}
