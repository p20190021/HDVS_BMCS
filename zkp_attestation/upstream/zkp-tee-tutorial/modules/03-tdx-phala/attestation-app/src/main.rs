use axum::{
    extract::Query,
    http::StatusCode,
    routing::get,
    Router,
};
use clap::{Parser, Subcommand};
use std::io::{self, Write};

#[derive(Parser)]
#[command(name = "tdx-phala-attestation")]
#[command(about = "Generate TDX attestation quote on Phala Cloud")]
struct Args {
    #[command(subcommand)]
    command: Option<Commands>,
}

#[derive(Subcommand)]
enum Commands {
    /// Generate attestation once and output to stdout
    Generate {
        /// Custom report data (64 bytes as hex string)
        #[arg(long)]
        report_data: Option<String>,
    },
    /// Run as HTTP server (for Phala Cloud deployment)
    Serve {
        #[arg(long, default_value = "8080")]
        port: u16,
    },
}

#[tokio::main]
async fn main() -> Result<(), Box<dyn std::error::Error>> {
    let args = Args::parse();

    match args.command {
        Some(Commands::Generate { report_data }) => {
            generate_attestation(report_data)?;
        }
        Some(Commands::Serve { port }) => {
            serve(port).await?;
        }
        None => {
            // Default: generate once
            generate_attestation(None)?;
        }
    }

    Ok(())
}

fn generate_attestation(report_data_hex: Option<String>) -> Result<Vec<u8>, Box<dyn std::error::Error>> {
    let report_data: [u8; 64] = if let Some(hex) = report_data_hex {
        let hex = hex.strip_prefix("0x").unwrap_or(&hex);
        let data = hex::decode(hex)?;
        if data.len() != 64 {
            return Err("report_data must be exactly 64 bytes".into());
        }
        let mut arr = [0u8; 64];
        arr.copy_from_slice(&data);
        arr
    } else {
        [0u8; 64]
    };

    let (_att_key_id, quote) = tdx_attest::get_quote(&report_data, None)?;

    io::stdout().write_all(&quote)?;
    eprintln!("Generated TDX quote: {} bytes", quote.len());

    Ok(quote)
}

async fn serve(port: u16) -> Result<(), Box<dyn std::error::Error>> {
    let app = Router::new()
        .route("/health", get(health))
        .route("/attestation", get(get_attestation));

    let addr = format!("0.0.0.0:{}", port);
    let listener = tokio::net::TcpListener::bind(&addr).await?;
    println!("TDX attestation server running on http://{}", addr);
    axum::serve(listener, app).await?;

    Ok(())
}

async fn health() -> &'static str {
    "OK"
}

#[derive(serde::Deserialize)]
struct AttestationQuery {
    report_data: Option<String>,
}

async fn get_attestation(Query(query): Query<AttestationQuery>) -> Result<Vec<u8>, StatusCode> {
    let report_data: [u8; 64] = if let Some(hex) = query.report_data {
        let hex = hex.strip_prefix("0x").unwrap_or(&hex);
        let data = hex::decode(hex).map_err(|_| StatusCode::BAD_REQUEST)?;
        if data.len() != 64 {
            return Err(StatusCode::BAD_REQUEST);
        }
        let mut arr = [0u8; 64];
        arr.copy_from_slice(&data);
        arr
    } else {
        [0u8; 64]
    };

    let (_att_key_id, quote) = tdx_attest::get_quote(&report_data, None)
        .map_err(|_| StatusCode::INTERNAL_SERVER_ERROR)?;

    Ok(quote)
}
