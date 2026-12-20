use super::*;
use crate::image::{Image, populate};
use crate::store::{Car, Freight, Store};
use crate::traffic::{Counts, tick};

fn exercise<S: Store>() -> Result<(), String> {
    let mut s = populate::<S>(65, 19, true);
    let mut counts = Counts::default();
    let mut scratch = [Car::default(); 65];
    for t in 0..160 {
        bench::toggle(&mut s, 65, t);
        counts.add(tick(&mut s, &mut scratch, t, t % 2 == 0, 1));
        let image = Image::capture(&mut s, t + 1, counts);
        assert_eq!(image.cars.len(), 65);
        assert_eq!(
            image
                .cars
                .iter()
                .map(|v| v.key.generation as usize)
                .sum::<usize>(),
            counts.exits
        );
        for group in image.cars.chunks(32) {
            for lane in [0, 1] {
                let mut occupants = group
                    .iter()
                    .filter(|c| c.motion.lane == lane || c.motion.target == lane)
                    .collect::<Vec<_>>();
                occupants.sort_by_key(|c| c.motion.x);
                for pair in occupants.windows(2) {
                    let gap =
                        pair[1].motion.x - i64::from(pair[1].driver.length) - pair[0].motion.x;
                    assert!(gap >= 60, "overlap in lane {lane} at step {t}, gap {gap}");
                }
            }
        }
        for car in &image.cars {
            assert_eq!(s.get(car.key.slot), *car);
            assert_eq!(
                car.motion.remaining == 0,
                car.motion.target == car.motion.lane
            );
            assert!((0..=car.driver.top).contains(&car.motion.speed));
        }
        if t == 8 {
            assert!(image.cars.iter().any(|c| c.motion.remaining > 0));
            let bytes = image.bytes()?;
            assert!(Image::decode(&bytes[..bytes.len() - 1]).is_err());
            s = Image::decode(&bytes)?.restore()?;
            assert_eq!(Image::capture(&mut s, t + 1, counts).bytes()?, bytes);
        }
    }
    assert!(counts.exits > 0 && counts.brakes > 0 && counts.released > 0);
    // A delayed retirement must not remove the current incarnation.
    let old = s.get(7);
    s.freight(7, Some(Freight(7)));
    s.remove(old.key);
    let new = traffic::initial(7, old.key.generation + 1);
    s.insert(new);
    s.remove(old.key);
    assert_eq!(s.get(7), new);
    s.each_freight(|k, _| assert_ne!(k.slot, 7));
    Ok(())
}

#[test]
fn identity_clearance_and_reuse() -> Result<(), String> {
    exercise::<plain::VecStore>()?;
    exercise::<plain::ColumnStore>()?;
    exercise::<ecs::Hecs>()?;
    exercise::<ecs::Bevy>()
}

#[test]
fn exact_cross_worker_replay() -> Result<(), String> {
    let result = proof::prove(Path::new("target/state-study-differences"), false)?;
    assert_eq!(result["exact_rows"], 1884);
    Ok(())
}

#[test]
fn missing_lane_retains_both_rows() -> Result<(), String> {
    let dir = std::env::temp_dir().join(format!("cities-state-evidence-{}", std::process::id()));
    std::fs::create_dir(&dir).map_err(|e| e.to_string())?;
    let before = br#"{"lanes":[1,2]}"#;
    let after = br#"{"lanes":[2]}"#;
    let r = proof::check_row(before, after, 9, "lane", &dir);
    assert!(r.is_err());
    let evidence = dir.join("lane-step-9-byte-10");
    for (name, row) in [
        ("reference.jsonl", before.as_slice()),
        ("candidate.jsonl", after.as_slice()),
    ] {
        let p = evidence.join(name);
        let b = std::fs::read(&p).map_err(|e| e.to_string())?;
        assert_eq!(&b[..b.len() - 1], row);
        std::fs::remove_file(p).map_err(|e| e.to_string())?;
    }
    std::fs::remove_dir(evidence).map_err(|e| e.to_string())?;
    std::fs::remove_dir(dir).map_err(|e| e.to_string())?;
    Ok(())
}

#[test]
fn invalid_dimensions_refused() {
    for args in [
        "--bench vec 0 0 0",
        "--bench hecs 1 0 0",
        "--resident bevy 2 5000001 1",
        "--bench mystery 10 0 10",
    ] {
        assert!(
            execute(
                &args
                    .split_whitespace()
                    .map(str::to_owned)
                    .collect::<Vec<_>>()
            )
            .is_err()
        );
    }
}
