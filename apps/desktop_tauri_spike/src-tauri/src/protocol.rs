//! Message format shared with `pyr_stateplot.interfaces.jsonl.protocol` (version 1.0).

use serde::Serialize;
use serde_json::{Value, json};

pub const PROTOCOL_VERSION: &str = "1.0";
pub const MAX_REQUEST_BYTES: usize = 64 * 1024;
pub const MAX_RESPONSE_BYTES: usize = 4 * 1024 * 1024;
pub const MAX_ROWS: u32 = 512;

/// The only operations this host will ever send.
pub const OPERATIONS: [&str; 12] = [
    "backend.info",
    "project.open",
    "project.close",
    "dataset.list",
    "dataset.rows",
    "experiment.list",
    "analysis.run",
    "analysis.list",
    "analysis.get",
    "graph.from_analysis",
    "graph.from_dataset",
    "cancel",
];

/// What the window is told when something goes wrong.
#[derive(Clone, Debug, PartialEq, Serialize)]
pub struct HostError {
    pub code: String,
    pub message: String,
    pub user_action: Option<String>,
}

impl HostError {
    pub fn new(code: &str, message: impl Into<String>) -> Self {
        Self { code: code.into(), message: message.into(), user_action: None }
    }

    pub fn invalid(message: &str) -> Self {
        Self::new("invalid_params", message)
    }
}

pub type Outcome = Result<Value, HostError>;

#[derive(Debug, PartialEq)]
pub enum Message {
    Ready,
    Progress { request_id: String, label: String, fraction: Option<f64> },
    /// `request_id` is missing when the backend could not read the request.
    Response { request_id: Option<String>, outcome: Outcome },
}

pub fn encode_request(
    request_id: &str,
    operation: &str,
    params: &Value,
) -> Result<Vec<u8>, HostError> {
    if !OPERATIONS.contains(&operation) {
        return Err(HostError::new("unknown_operation", "Unknown operation"));
    }
    if !params.is_object() {
        return Err(HostError::invalid("Parameters must be an object"));
    }
    let message = json!({
        "protocol_version": PROTOCOL_VERSION,
        "request_id": request_id,
        "operation": operation,
        "params": params,
    });
    let mut line = message.to_string().into_bytes();
    line.push(b'\n');
    if line.len() > MAX_REQUEST_BYTES {
        return Err(HostError::new("message_too_large", "The request is too large"));
    }
    Ok(line)
}

/// Read one line from the backend. An error means the backend broke the protocol.
pub fn decode(line: &[u8]) -> Result<Message, String> {
    let value: Value = serde_json::from_slice(line).map_err(|_| "not valid JSON".to_string())?;
    let text = |name: &str| value.get(name).and_then(Value::as_str);
    if text("protocol_version") != Some(PROTOCOL_VERSION) {
        return Err("another protocol version".into());
    }
    let request_id = text("request_id").map(str::to_string);
    match text("type") {
        Some("ready") => Ok(Message::Ready),
        Some("progress") => Ok(Message::Progress {
            request_id: request_id.ok_or("progress without a request")?,
            label: text("label").ok_or("progress without a label")?.to_string(),
            fraction: value.get("fraction").and_then(Value::as_f64),
        }),
        Some("response") => {
            let outcome = match value.get("ok").and_then(Value::as_bool) {
                Some(true) => match value.get("result") {
                    Some(result) if result.is_object() => Ok(result.clone()),
                    _ => return Err("a response without a result".into()),
                },
                Some(false) => {
                    let error = value.get("error").ok_or("a failure without an error")?;
                    let part = |name: &str| error.get(name).and_then(Value::as_str);
                    Err(HostError {
                        code: part("code").ok_or("an error without a code")?.to_string(),
                        message: part("message").ok_or("an error without a message")?.to_string(),
                        user_action: part("user_action").map(str::to_string),
                    })
                }
                None => return Err("a response without a status".into()),
            };
            Ok(Message::Response { request_id, outcome })
        }
        _ => Err("an unknown kind of message".into()),
    }
}

/// Record identifiers are lower-case version-4 UUIDs.
pub fn is_record_id(text: &str) -> bool {
    text.len() == 36
        && text.bytes().enumerate().all(|(i, c)| match i {
            8 | 13 | 18 | 23 => c == b'-',
            14 => c == b'4',
            19 => matches!(c, b'8' | b'9' | b'a' | b'b'),
            _ => matches!(c, b'0'..=b'9' | b'a'..=b'f'),
        })
}

pub fn check_record_id(text: &str) -> Result<(), HostError> {
    if is_record_id(text) { Ok(()) } else { Err(HostError::invalid("Not a record identifier")) }
}

#[cfg(test)]
mod tests {
    use super::*;

    const ID: &str = "0d5f1c84-f8cf-4123-aa98-6b5005ae152c";

    #[test]
    fn requests_are_one_line_and_limited() {
        let line = encode_request("r1", "project.open", &json!({"path": "a\nb"})).unwrap();
        assert_eq!(line.iter().filter(|c| **c == b'\n').count(), 1);
        assert!(line.ends_with(b"\n"));
        let long = json!({"path": "x".repeat(MAX_REQUEST_BYTES)});
        assert_eq!(
            encode_request("r1", "project.open", &long).unwrap_err().code,
            "message_too_large"
        );
    }

    #[test]
    fn only_listed_operations_are_sent() {
        for operation in ["", "shell", "project.delete", "dataset.rows "] {
            let error = encode_request("r1", operation, &json!({})).unwrap_err();
            assert_eq!(error.code, "unknown_operation");
        }
        assert!(encode_request("r1", "dataset.list", &json!([])).is_err());
    }

    #[test]
    fn well_formed_messages_are_read() {
        assert_eq!(decode(br#"{"protocol_version":"1.0","type":"ready"}"#), Ok(Message::Ready));
        assert_eq!(
            decode(br#"{"protocol_version":"1.0","type":"response","request_id":"r1","ok":true,"result":{"a":1}}"#),
            Ok(Message::Response { request_id: Some("r1".into()), outcome: Ok(json!({"a": 1})) })
        );
        assert_eq!(
            decode(br#"{"protocol_version":"1.0","type":"response","request_id":null,"ok":false,"error":{"code":"c","message":"m","user_action":null}}"#),
            Ok(Message::Response { request_id: None, outcome: Err(HostError::new("c", "m")) })
        );
    }

    #[test]
    fn malformed_messages_are_refused() {
        for line in [
            "",
            "print from a library",
            "[]",
            r#"{"type":"ready"}"#,
            r#"{"protocol_version":"2.0","type":"ready"}"#,
            r#"{"protocol_version":"1.0","type":"run"}"#,
            r#"{"protocol_version":"1.0","type":"response","request_id":"r1"}"#,
            r#"{"protocol_version":"1.0","type":"response","request_id":"r1","ok":true}"#,
            r#"{"protocol_version":"1.0","type":"response","request_id":"r1","ok":true,"result":[]}"#,
            r#"{"protocol_version":"1.0","type":"response","request_id":"r1","ok":false}"#,
            r#"{"protocol_version":"1.0","type":"progress","label":"x"}"#,
        ] {
            assert!(decode(line.as_bytes()).is_err(), "{line}");
        }
    }

    #[test]
    fn record_ids_are_strict() {
        assert!(is_record_id(ID));
        for text in [
            "",
            "..",
            "../../etc/passwd",
            &ID.to_uppercase(),
            &ID.replace('-', "0"),
            &format!("{ID}x"),
            &ID.replace("-4123", "-1123"),
            &ID.replace("-aa98", "-ca98"),
        ] {
            assert!(!is_record_id(text), "{text}");
        }
    }
}
