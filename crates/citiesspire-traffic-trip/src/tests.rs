use serde_json::{Value, json};

use crate::{Endpoint, NodeId, TripProposal, VehicleId};

const VEHICLE: &str = "vehicle_20231002-c045-4884-9712-81933fe47943";
const FIRST: &str = "citizen_a4655e1a-5215-4393-bbb8-d7d336f72478";
const SECOND: &str = "citizen_b60dbac4-d4c8-4a60-9bd4-91881614bb55";

fn command() -> Value {
    json!({
        "version": 1, "source": "clinic", "key": "AM_01-b",
        "trip": {
            "origin": "elm.entry", "destination": "hospital.exit",
            "vehicle_type": "van", "desired_departure_time": 0,
            "vehicle_id": null, "traveler_ids": []
        }
    })
}

#[test]
fn round_trip_preserves_boundaries_and_traveler_order() -> Result<(), String> {
    let mut value = command();
    assert_eq!(TripProposal::from_value(&value)?.to_value(), value);
    value["trip"]["desired_departure_time"] = json!(u32::MAX);
    value["trip"]["vehicle_id"] = json!(VEHICLE);
    // The engine adjudicates duplicates. The wire preserves the submitted evidence.
    value["trip"]["traveler_ids"] = json!([SECOND, FIRST, SECOND]);
    assert_eq!(TripProposal::from_value(&value)?.to_value(), value);
    Ok(())
}

#[test]
fn exact_shape_includes_nullable_fields() {
    for path in ["", "/trip"] {
        let mut value = command();
        if let Some(Value::Object(object)) = value.pointer_mut(path) {
            object.insert("seed".into(), json!(42));
        }
        assert!(TripProposal::from_value(&value).is_err());
    }
    let mut value = command();
    if let Value::Object(trip) = &mut value["trip"] {
        trip.remove("vehicle_id");
    }
    assert!(TripProposal::from_value(&value).is_err());
}

#[test]
fn reject_bad_types_and_non_integer_numbers() {
    for invalid in [
        json!(-1),
        json!(4294967296_u64),
        json!(1.0),
        json!("1"),
        json!(true),
        Value::Null,
    ] {
        let mut value = command();
        value["version"] = invalid.clone();
        assert!(TripProposal::from_value(&value).is_err());
        let mut value = command();
        value["trip"]["desired_departure_time"] = invalid;
        assert!(TripProposal::from_value(&value).is_err());
    }
    for invalid in [Value::Null, json!([null]), json!(FIRST), json!([VEHICLE])] {
        let mut value = command();
        value["trip"]["traveler_ids"] = invalid;
        assert!(TripProposal::from_value(&value).is_err());
    }
}

#[test]
fn native_and_wire_validation_agree() -> Result<(), String> {
    for invalid in ["", "a b", "á", "x/y", "a\n"] {
        let mut proposal = TripProposal::from_value(&command())?;
        proposal.id.key = invalid.into();
        assert!(proposal.validate().is_err());
        assert!(TripProposal::from_value(&proposal.to_value()).is_err());
    }
    for invalid in [
        FIRST.to_owned(),
        VEHICLE.replace("c045", "C045"),
        VEHICLE.replace("-4884", "-7884"),
        VEHICLE.replace("-9712", "-0712"),
        VEHICLE.replace('-', ""),
    ] {
        assert!(invalid.parse::<VehicleId>().is_err());
        let mut value = command();
        value["trip"]["vehicle_id"] = json!(invalid);
        assert!(TripProposal::from_value(&value).is_err());
    }
    Ok(())
}

#[test]
fn an_endpoint_is_an_id_or_a_name() -> Result<(), String> {
    let id = NodeId::named("town", "home");
    let mut proposal = TripProposal::from_value(&command())?;
    proposal.trip.origin = id.into();
    proposal.trip.destination = "work".into();
    proposal.validate()?;
    let value = proposal.to_value();
    assert_eq!(value["trip"]["origin"], json!(id));
    assert_eq!(value["trip"]["destination"], "work");
    assert_eq!(TripProposal::from_value(&value)?, proposal);
    // Only an exact ID is one. A name must not be mistaken for one later.
    let shouted = id.to_string().to_uppercase();
    assert_eq!(Endpoint::from(shouted.clone()), Endpoint::Name(shouted));
    for name in [id.to_string(), "no spaces".into(), String::new()] {
        proposal.trip.origin = Endpoint::Name(name);
        assert!(proposal.validate().is_err());
    }
    Ok(())
}
