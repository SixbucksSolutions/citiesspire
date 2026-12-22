use super::*;

const VEHICLE: &str = "vehicle_20231002-c045-4884-9712-81933fe47943";
const FIRST: &str = "citizen_a4655e1a-5215-4393-bbb8-d7d336f72478";
const SECOND: &str = "citizen_b60dbac4-d4c8-4a60-9bd4-91881614bb55";

#[test]
fn ids_are_compact_and_keep_their_text() -> Result<(), String> {
    let vehicle: VehicleId = VEHICLE.parse()?;
    assert_eq!(size_of::<VehicleId>(), 16);
    assert_eq!(vehicle.to_string(), VEHICLE);
    assert_eq!(format!("{vehicle:?}"), VEHICLE);
    assert_eq!(json!(vehicle), json!(VEHICLE));
    let read: Result<VehicleId, _> = serde_json::from_value(json!(VEHICLE));
    assert_eq!(read.map_err(|e| e.to_string())?, vehicle);
    // Order matches the order of the text.
    let (first, second): (TravelerId, TravelerId) = (FIRST.parse()?, SECOND.parse()?);
    assert!(first < second);
    Ok(())
}

#[test]
fn only_the_exact_text_of_the_right_kind_is_accepted() {
    for text in [
        FIRST.to_owned(),
        VEHICLE.replace("vehicle_", ""),
        VEHICLE.replace('_', "-"),
        VEHICLE.replace("c045", "C045"),
        VEHICLE.replace("-4884", "-7884"),
        VEHICLE.replace("-9712", "-0712"),
        VEHICLE.replace('-', ""),
        format!(" {VEHICLE}"),
    ] {
        let error = text.parse::<VehicleId>();
        assert_eq!(error, Err("Invalid vehicle ID".into()), "{text}");
        assert!(serde_json::from_value::<VehicleId>(json!(text)).is_err());
    }
}

#[test]
fn only_recordings_contain_the_time() {
    let run = RunId::now();
    assert!(run.to_string().starts_with("run_"));
    assert_eq!(run.to_string().parse(), Ok(run));
    assert_ne!(run, RunId::now());
    assert!(VehicleId::from_uuid(run.uuid()).is_err());
    assert!(RunId::from_uuid(VehicleId::named("m", "v").uuid()).is_err());
}

/// Shared with the Python reference in prototypes/milestones/sim_identity.py.
#[test]
fn known_reference_ids() -> Result<(), String> {
    for (id, text) in [
        (
            VehicleId::create(42, "peninsula", &json!(5))?.to_string(),
            "vehicle_6b009084-d5cd-4b46-b9bf-b32b50c4c088",
        ),
        (
            VehicleId::create(42, "bay-workday", &json!(["west", 0]))?.to_string(),
            "vehicle_f2be827b-7cc5-4b3d-96fb-70c94d61366e",
        ),
        (
            VehicleId::create(-7, "世界", &json!(["café", -2]))?.to_string(),
            "vehicle_75d54d36-f0b4-41d2-ae8b-9e0b3433c638",
        ),
    ] {
        assert_eq!(id, text);
    }
    Ok(())
}

#[test]
fn a_creation_key_must_be_stable() {
    for key in [
        json!(null),
        json!(true),
        json!(1.5),
        json!(""),
        json!([]),
        json!([[1]]),
    ] {
        assert!(VehicleId::create(42, "world", &key).is_err());
    }
    assert!(VehicleId::create(42, " ", &json!(1)).is_err());
}

#[test]
fn a_name_gives_each_kind_and_map_its_own_id() {
    let node = NodeId::named("oakland", "main");
    assert_eq!(node, NodeId::named("oakland", "main"));
    assert_ne!(node, NodeId::named("berkeley", "main"));
    assert_ne!(node.uuid(), LinkId::named("oakland", "main").uuid());
}
