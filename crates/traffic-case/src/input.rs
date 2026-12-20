#![forbid(unsafe_code)]

use std::fmt;

use serde_core::de::{self, Deserialize, Deserializer, MapAccess, SeqAccess, Visitor};
use serde_json::{Map, Value};

pub const LIMIT: usize = 256 * 1024;
const MAX_INTEGER: i64 = (1_i64 << 53) - 1;

struct Strict(Value);

impl<'de> Deserialize<'de> for Strict {
    fn deserialize<D: Deserializer<'de>>(deserializer: D) -> Result<Self, D::Error> {
        deserializer.deserialize_any(StrictVisitor)
    }
}

struct StrictVisitor;

impl<'de> Visitor<'de> for StrictVisitor {
    type Value = Strict;

    fn expecting(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        formatter.write_str("JSON with unique keys and exact interoperable integers")
    }

    fn visit_bool<E: de::Error>(self, value: bool) -> Result<Strict, E> {
        Ok(Strict(Value::Bool(value)))
    }

    fn visit_unit<E: de::Error>(self) -> Result<Strict, E> {
        Ok(Strict(Value::Null))
    }

    fn visit_str<E: de::Error>(self, value: &str) -> Result<Strict, E> {
        Ok(Strict(Value::String(value.to_owned())))
    }

    fn visit_string<E: de::Error>(self, value: String) -> Result<Strict, E> {
        Ok(Strict(Value::String(value)))
    }

    fn visit_i64<E: de::Error>(self, value: i64) -> Result<Strict, E> {
        if !(-MAX_INTEGER..=MAX_INTEGER).contains(&value) {
            return Err(E::custom(
                "Integer outside the exact interoperability range",
            ));
        }
        Ok(Strict(Value::from(value)))
    }

    fn visit_u64<E: de::Error>(self, value: u64) -> Result<Strict, E> {
        let value = i64::try_from(value).map_err(E::custom)?;
        self.visit_i64(value)
    }

    fn visit_f64<E: de::Error>(self, _value: f64) -> Result<Strict, E> {
        Err(E::custom(
            "Fixture numbers must be integers; negative zero is forbidden",
        ))
    }

    fn visit_seq<A: SeqAccess<'de>>(self, mut sequence: A) -> Result<Strict, A::Error> {
        let mut values = Vec::new();
        while let Some(Strict(value)) = sequence.next_element()? {
            values.push(value);
        }
        Ok(Strict(Value::Array(values)))
    }

    fn visit_map<A: MapAccess<'de>>(self, mut object: A) -> Result<Strict, A::Error> {
        let mut values = Map::new();
        while let Some(key) = object.next_key::<String>()? {
            if values.contains_key(&key) {
                return Err(de::Error::custom("Duplicate fixture object key"));
            }
            let Strict(value) = object.next_value()?;
            values.insert(key, value);
        }
        Ok(Strict(Value::Object(values)))
    }
}

/// Parse exactly one bounded UTF-8 fixture object without losing duplicate keys.
pub fn parse(data: &[u8]) -> Result<Value, String> {
    if data.len() > LIMIT {
        return Err("Fixture exceeds 256 KiB".to_owned());
    }
    let text = std::str::from_utf8(data).map_err(|error| error.to_string())?;
    let mut deserializer = serde_json::Deserializer::from_str(text);
    let Strict(value) =
        Strict::deserialize(&mut deserializer).map_err(|error| error.to_string())?;
    deserializer.end().map_err(|error| error.to_string())?;
    if !value.as_object().is_some_and(|object| !object.is_empty()) {
        return Err("A fixture must be a nonempty JSON object".to_owned());
    }
    Ok(value)
}

/// Check the complete pinned input document, allowing only its declared intervention.
pub fn validate(doc: &Value) -> Result<(), String> {
    let case = doc
        .get("case")
        .and_then(Value::as_str)
        .ok_or("Missing fixture case")?;
    // Pin the canonical INPUT with its single mutable field replaced by null.
    // Generate from Python's fixture_lab.generate, not a file supplied to the
    // build. No copy of the vehicle list or expected report goes into the binary.
    let (fingerprint, pointer) = match case {
        "queue" => (
            "23c5bf0acd7514a393fe2f55068867aa03a660adeefd5e8abf1381523c7e221a",
            "/body/inputs/commands/2/after_tick",
        ),
        "merge" => (
            "9300954da46729048fbf634cdcccebb9e6cb9ac34a997478019e9bf0d8e5b985",
            "/body/inputs/requests/2/lane",
        ),
        "lane_choice" => (
            "f2d56fad965ed58f59e30a2d255aa024c701f959a3bac7a0b1a158e0ab7e160a",
            "/body/inputs/requests/0/profile/threshold",
        ),
        "diversion" => (
            "1a6fd09922827de87caddfecfcef06fb7862151311961f1cc4afa131981b61c8",
            "/body/inputs/commands/3/after_tick",
        ),
        _ => return Err("Unsupported fixture case".to_owned()),
    };
    let intervention = doc.pointer(pointer).ok_or("Missing intervention field")?;
    // Value::as_i64 also accepts small unsigned integers, but rejects floats and booleans.
    let value = intervention
        .as_i64()
        .ok_or("Intervention must be an integer")?;
    let valid = match case {
        "queue" => (1..60).contains(&value),
        "merge" => matches!(value, 1 | 2),
        "lane_choice" => (0..=10000).contains(&value),
        "diversion" => matches!(value, 28 | 32),
        _ => false,
    };
    if !valid {
        return Err("Intervention outside supported range".to_owned());
    }
    let mut fixed = doc.clone();
    *fixed
        .pointer_mut(pointer)
        .ok_or("Invalid pinned intervention path")? = Value::Null;
    let normalized = serde_json::to_vec(&fixed).map_err(|e| e.to_string())?;
    if blake2s_simd::blake2s(&normalized).to_hex().as_str() != fingerprint {
        return Err("Unexpected change to fixed v1 inputs".to_owned());
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::{LIMIT, parse, validate};
    use serde_json::Value;

    #[test]
    fn rejects_ambiguous_or_unsupported_json() {
        for data in [
            r#"{}"#,
            r#"[]"#,
            r#"null"#,
            r#"true"#,
            r#"1"#,
            r#"{"a":1,"a":2}"#,
            r#"{"a":1,"\u0061":2}"#,
            r#"{"nested":[{"a":1,"a":2}]}"#,
            r#"{"a":-0}"#,
            r#"{"a":1.0}"#,
            r#"{"a":1e0}"#,
            r#"{"a":9007199254740992}"#,
            r#"{"a":-9007199254740992}"#,
            r#"{"a":18446744073709551616}"#,
            r#"{"a":NaN}"#,
            r#"{"a":"\ud800"}"#,
            r#"{"\udfff":0}"#,
            r#"{"a":1}{}"#,
            r#"{"a":01}"#,
            r#"{"a":1,}"#,
        ] {
            assert!(parse(data.as_bytes()).is_err(), "accepted {data}");
        }
        assert!(parse(b"{\"a\":\"\xff\"}").is_err());
        assert!(parse(&vec![b' '; LIMIT + 1]).is_err());
        let deep = format!("{{\"a\":{}0{}}}", "[".repeat(256), "]".repeat(256));
        assert!(parse(deep.as_bytes()).is_err());
    }

    #[test]
    fn accepts_exact_integer_limits_and_unicode() -> Result<(), String> {
        let data = br#"{"min":-9007199254740991,"max":9007199254740991,"zero":0,"unicode":"\ud83d\ude80","nested":[true,false,null]}"#;
        assert!(parse(data).is_ok());
        let mut padded = br#"{"a":1}"#.to_vec();
        padded.resize(LIMIT, b' ');
        assert!(parse(&padded).is_ok());
        Ok(())
    }

    #[test]
    fn validates_pinned_inputs_and_only_approved_interventions() -> Result<(), String> {
        type Case = (&'static [u8], &'static str, &'static [i64], &'static [i64]);
        let cases: [Case; 4] = [
            (
                include_bytes!("../../../prototypes/milestones/fixtures/v1/queue.json"),
                "/body/inputs/commands/2/after_tick",
                &[1, 44, 59],
                &[0, 60],
            ),
            (
                include_bytes!("../../../prototypes/milestones/fixtures/v1/merge.json"),
                "/body/inputs/requests/2/lane",
                &[1, 2],
                &[0, 3],
            ),
            (
                include_bytes!("../../../prototypes/milestones/fixtures/v1/lane_choice.json"),
                "/body/inputs/requests/0/profile/threshold",
                &[0, 10000],
                &[-1, 10001],
            ),
            (
                include_bytes!("../../../prototypes/milestones/fixtures/v1/diversion.json"),
                "/body/inputs/commands/3/after_tick",
                &[28, 32],
                &[27, 29, 33],
            ),
        ];
        for (bytes, pointer, accepted, rejected) in cases {
            let original = parse(bytes)?;
            validate(&original)?;
            for number in accepted.iter().chain(rejected) {
                let mut changed = original.clone();
                *changed.pointer_mut(pointer).ok_or("missing test path")? = Value::from(*number);
                assert_eq!(validate(&changed).is_ok(), accepted.contains(number));
            }
            for bad in [Value::Bool(true), Value::from(1.0), Value::Null] {
                let mut changed = original.clone();
                *changed.pointer_mut(pointer).ok_or("missing test path")? = bad;
                assert!(validate(&changed).is_err());
            }
            for pointer in ["/seed", "/schema", "/body/units"] {
                let mut changed = original.clone();
                *changed.pointer_mut(pointer).ok_or("missing fixed path")? = Value::Null;
                assert!(validate(&changed).is_err());
            }
            let mut changed = original.clone();
            changed
                .as_object_mut()
                .ok_or("missing object")?
                .insert("extra".to_owned(), Value::Null);
            assert!(validate(&changed).is_err());
        }
        Ok(())
    }
}
