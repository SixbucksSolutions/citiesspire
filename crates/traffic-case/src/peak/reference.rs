//! Five-lane #0051 comparison, ported from prototypes/milestones/day_flow.py.
//! The point queues have assumed capacities and no individual car following.

use super::Counts;
use crate::workday::DemandEvent;

// Exact ticks per second for all five service rates. Only observations round.
const SECOND: u64 = 1_950;
const HOUR: u64 = 3_600 * SECOND;
const FEED: u64 = 180 * SECOND;
const DECK: u64 = 420 * SECOND;
const EXIT: u64 = 180 * SECOND;
const LANES: usize = 5;

#[derive(Clone, Default)]
struct Events {
    requested: usize,
    admitted: usize,
    ready_to_transfer: usize,
    transferred: usize,
    ready_to_exit: usize,
    finished: usize,
}

/// Start with empty roads. Sample i counts public event seconds strictly
/// before start + i + 1. A transfer at the free-flow time adds no queue.
pub(super) fn run(
    demand: &[DemandEvent],
    west: bool,
    start: u32,
    end: u32,
) -> Result<Vec<Counts>, String> {
    let duration = end.checked_sub(start).ok_or("Reversed reference window")?;
    let seconds = usize::try_from(duration).map_err(|_| "Reference window too long")?;
    // The last bucket absorbs events outside the observation window. All
    // clocks below are relative to start, including the release times.
    let mut events = vec![Events::default(); seconds + 1];
    let index = |ticks: u64| {
        usize::try_from(ticks.div_ceil(SECOND))
            .unwrap_or(seconds)
            .min(seconds)
    };
    let (direction, feeder_rate, exit_rate) = if west {
        ("west", 10_800, 6_500)
    } else {
        ("east", 12_000, 7_500)
    };
    let mut feeder_ready = 0;
    let mut lane_ready = [0; LANES];
    let mut exit_ready = 0;
    let mut last_entered = 0;
    let mut last_received = 0;
    let mut feed = [0; 600];
    let mut deck = [0; 900 * LANES];
    let mut exits = [0; 500];
    let mut previous = start;
    for (i, r) in demand.iter().enumerate() {
        if r.direction != direction || !(previous..end).contains(&r.second) {
            return Err(format!(
                "Invalid {direction} reference demand event at slot {}",
                r.slot
            ));
        }
        previous = r.second;
        let requested = u64::from(r.second - start) * SECOND;
        // FIFO lets each admission reuse the slot vacated one capacity ago.
        // Trucks occupy one slot but delay the next service by two headways.
        let f = i % feed.len();
        let d = i % deck.len();
        let x = i % exits.len();
        let admitted = requested.max(feeder_ready).max(feed[f]);
        let lane = lane_ready
            .iter_mut()
            .min()
            .ok_or("Missing reference lane")?;
        let entered = (admitted + FEED).max(*lane).max(last_entered).max(deck[d]);
        let received = (entered + DECK).max(last_received).max(exits[x]);
        let finished = (received + EXIT).max(exit_ready);
        let factor = if r.truck { 2 } else { 1 };
        feeder_ready = admitted + factor * (HOUR / feeder_rate);
        *lane = entered + factor * (HOUR / 1_800);
        exit_ready = finished + factor * (HOUR / exit_rate);
        last_entered = entered;
        last_received = received;
        feed[f] = entered;
        deck[d] = received;
        exits[x] = finished;

        events[index(requested)].requested += 1;
        events[index(admitted)].admitted += 1;
        events[index(admitted + FEED)].ready_to_transfer += 1;
        events[index(entered)].transferred += 1;
        events[index(entered + DECK)].ready_to_transfer += 1;
        events[index(received)].transferred += 1;
        events[index(received + EXIT)].ready_to_exit += 1;
        events[index(finished)].finished += 1;
    }

    let mut counts = Counts::default();
    let mut transfer_queue = 0;
    let mut samples = Vec::with_capacity(seconds);
    for e in events.into_iter().take(seconds) {
        counts.requested += e.requested;
        counts.arrived += e.finished;
        counts.offmap = counts.offmap + e.requested - e.admitted;
        counts.active = counts.active + e.admitted - e.finished;
        counts.exit_queue = counts.exit_queue + e.ready_to_exit - e.finished;
        transfer_queue = transfer_queue + e.ready_to_transfer - e.transferred;
        counts.waiting = counts.offmap + transfer_queue + counts.exit_queue;
        samples.push(counts);
    }
    Ok(samples)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn fields(c: Counts) -> [usize; 6] {
        [
            c.requested,
            c.active,
            c.offmap,
            c.waiting,
            c.arrived,
            c.exit_queue,
        ]
    }

    #[test]
    fn truck_holds_two_headways_and_public_events_round_up() -> Result<(), String> {
        let demand: Vec<_> = (0..5)
            .map(|slot| DemandEvent {
                second: 100,
                direction: "west",
                slot,
                truck: slot == 0,
                vehicle: crate::workday::any_ids(slot).0,
                driver: crate::workday::any_ids(slot).1,
            })
            .collect();
        let samples = run(&demand, true, 100, 884)?;
        assert_eq!(samples.len(), 784);
        assert_eq!(fields(samples[0]), [5, 1, 4, 4, 0, 0]);
        assert_eq!(fields(samples[1]), [5, 3, 2, 2, 0, 0]);
        assert_eq!(fields(samples[779]), [5, 5, 0, 0, 0, 0]);
        assert_eq!(fields(samples[780]), [5, 4, 0, 0, 1, 0]);
        assert_eq!(fields(samples[781]), [5, 4, 0, 2, 1, 2]);
        assert_eq!(fields(samples[782]), [5, 2, 0, 2, 3, 2]);
        assert_eq!(fields(samples[783]), [5, 0, 0, 0, 5, 0]);
        Ok(())
    }

    #[test]
    fn matches_python_day_flow_across_the_gate() -> Result<(), String> {
        let mut west = Vec::new();
        let mut east = Vec::new();
        let result = crate::workday::run(42, 1, |r| {
            if r.second >= 36_000 {
                return Err("End of gate".into());
            }
            if r.second >= 10_800 {
                if r.direction == "west" {
                    west.push(r);
                } else {
                    east.push(r);
                }
            }
            Ok(())
        });
        assert_eq!(result, Err("End of gate".into()));
        // Python 3.15 day_flow.simulate(day_demand.demand(42, direction)
        // filtered by gate and slot, direction, 5). Sum the six public counts
        // over cutoffs 10,801..=36,000 by bisect_left on each event sequence.
        let expected_west = [
            [623094131, 111719788, 15570274, 91780090, 495804069, 3791106],
            [311547036, 18597489, 5853, 7914, 292943694, 2061],
            [155764067, 9297523, 0, 34, 146466544, 34],
        ];
        let expected_east = [
            [239557801, 20994273, 9418, 12136, 218554110, 2655],
            [119766308, 10495496, 2259, 2267, 109268553, 8],
            [59886377, 5247897, 0, 0, 54638480, 0],
        ];
        for (is_west, mut demand, expected) in
            [(true, west, expected_west), (false, east, expected_east)]
        {
            for (quarters, oracle) in [4, 2, 1].into_iter().zip(expected) {
                demand.retain(|r| r.slot % 4 < quarters);
                let mut totals = [0; 6];
                for sample in run(&demand, is_west, 10_800, 36_000)? {
                    for (sum, value) in totals.iter_mut().zip(fields(sample)) {
                        *sum += value;
                    }
                }
                assert_eq!(totals, oracle, "west={is_west}, quarters={quarters}");
            }
        }
        Ok(())
    }
}
