use axum::{
    body::Bytes,
    extract::State,
    http::StatusCode,
    routing::{get, post},
    Router,
};
use std::sync::Arc;
use tokio::sync::RwLock;

#[derive(Clone, Default)]
struct AppState {
    attestation: Arc<RwLock<Option<Vec<u8>>>>,
}

#[tokio::main]
async fn main() {
    let state = AppState::default();

    let app = Router::new()
        .route("/health", get(health))
        .route("/attestation", get(get_attestation))
        .route("/attestation", post(set_attestation))
        .with_state(state);

    let listener = tokio::net::TcpListener::bind("0.0.0.0:8080").await.unwrap();
    println!("Attestation hoster running on http://0.0.0.0:8080");
    axum::serve(listener, app).await.unwrap();
}

async fn health() -> &'static str {
    "OK"
}

async fn get_attestation(State(state): State<AppState>) -> Result<Vec<u8>, StatusCode> {
    let attestation = state.attestation.read().await;
    attestation.clone().ok_or(StatusCode::NOT_FOUND)
}

async fn set_attestation(State(state): State<AppState>, body: Bytes) -> StatusCode {
    let mut attestation = state.attestation.write().await;
    *attestation = Some(body.to_vec());
    StatusCode::OK
}
