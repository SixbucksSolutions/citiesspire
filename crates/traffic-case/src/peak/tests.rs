use super::*;
use std::{error::Error, path::PathBuf};
use uuid::Uuid;
type Test = Result<(), Box<dyn Error>>;

fn output() -> Result<PathBuf, Box<dyn Error>> {
    let root = std::env::temp_dir().join(format!("peak-case-{}", Uuid::now_v7()));
    fs::create_dir(&root)?;
    Ok(root)
}

fn demand_event(second: u32, direction: &'static str, slot: u32) -> DemandEvent {
    let make =
        |kind| crate::identity::entity_id(42, "bay-workday", kind, &json!([direction, slot]));
    DemandEvent {
        second,
        direction,
        slot,
        truck: false,
        vehicle: make("vehicle")
            .and_then(|id| id.parse())
            .expect("Valid identity"),
        driver: make("citizen")
            .and_then(|id| id.parse())
            .expect("Valid identity"),
    }
}

#[test]
fn first_diverging_birth_uses_city_time() -> Test {
    let dir = output()?;
    let one = [
        vec![demand_event(START + 1, "west", 1)],
        vec![demand_event(START, "east", 3)],
    ];
    let mut other = one.clone();
    other[0].clear();
    other[1][0].truck = true;
    assert!(compare_inputs(&dir, &one, &other).is_err());
    let bad: Value = serde_json::from_slice(&fs::read(dir.join("difference.json"))?)?;
    assert_eq!(bad["second"], START);
    assert_eq!(bad["direction"], "east");
    assert_eq!(bad["one"]["class"], "car");
    assert_eq!(bad["two"]["class"], "truck");
    fs::remove_dir_all(dir)?;
    Ok(())
}

#[test]
fn pose_mismatch_retains_exact_coordinates_and_stops_worker() -> Test {
    let dir = output()?;
    let demand = [vec![demand_event(START, "west", 3)], vec![]];
    let mut visited = 0;
    let result = schedule::compare(&demand, START + 20, |second, one, two| {
        visited += 1;
        assert_eq!(second, START);
        let mut changed = [Batch::default(), Batch::default()];
        changed[0].poses = two[0].poses.clone();
        changed[0].counts = two[0].counts;
        changed[0].ends = two[0].ends;
        changed[0].poses[3].front += 1;
        changed[0].counts[8].active = 100;
        for sub in 0..STEPS {
            matched(&dir, sub, sub, one, &changed)?;
        }
        Ok(())
    });
    assert!(result.is_err());
    assert_eq!(visited, 1);
    let bad: Value = serde_json::from_slice(&fs::read(dir.join("difference.json"))?)?;
    assert_eq!(bad["step"], 3);
    assert_eq!(bad["expected"][0], 3);
    assert_eq!(
        bad["expected"][2].as_i64().ok_or("no expected")? + 1,
        bad["actual"][2].as_i64().ok_or("no actual")?
    );
    fs::remove_dir_all(dir)?;
    Ok(())
}

#[test]
fn fixed_paths_and_cutoff_recording() -> Test {
    use crate::workday::Routes;
    let dir = output()?;
    let paths = peak_paths()?;
    let fixed = FixedPaths(&paths);
    assert_eq!(fixed.endpoints(0, 2)?.1, "west.sf.ramp.1");
    assert_eq!(
        fixed.endpoints(1, 8)?,
        ("east.sf.approach.4", "east.oakland.ramp.1")
    );
    assert_eq!(paths["west"][2][4], "west.sf.ramp.1");
    assert_eq!(paths["east"][3][6], "east.oakland.ramp.1");
    let mut last = demand_event(START + 59, "east", 4);
    last.truck = true;
    let source = [
        vec![demand_event(START, "west", 1)],
        vec![last.clone(), demand_event(START + 60, "east", 5)],
    ];
    let stats = stage(&dir, &paths, &source, 4, START + 60)?;
    let path = dir.join("peak-100.jsonl");
    let before = fs::read(&path)?;
    let mut count = 0;
    let mut ids = Vec::new();
    let mut frames = Vec::new();
    for record in crate::stream_compare::lines(&path)? {
        let line = record?;
        assert_eq!(line.last(), Some(&b'\n'));
        let doc: Value = serde_json::from_slice(&line)?;
        assert_eq!(doc["tick"], count);
        assert_eq!(doc["substep"], count % STEPS);
        assert_eq!(doc["state"]["sample"]["second"], 10800 + count / STEPS);
        if let Some(f) = doc["state"]["sample"].get("minute") {
            frames.push(f.clone());
        }
        for birth in doc["state"]["sample"]["births"]
            .as_array()
            .ok_or("No births")?
        {
            ids.push(birth["vehicle"]["id"].clone());
        }
        count += 1;
    }
    assert_eq!(ids.len(), 2);
    assert_eq!(ids[1], json!(last.vehicle));
    assert_eq!(count, 720);
    assert_eq!(stats["receipt"]["matched"], count);
    assert_eq!(frames.len(), 1);
    assert_eq!(frames[0]["micro"], stats["micro"]);
    assert_eq!(frames[0]["fifo"], stats["fifo"]);
    assert!(stage(&dir, &paths, &source, 4, START + 60).is_err());
    assert_eq!(before, fs::read(path)?);
    fs::remove_dir_all(dir)?;
    Ok(())
}
