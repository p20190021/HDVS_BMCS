use clap::Parser;
use std::io::{self, Write};
use tdx::Tdx;
use tdx::device::DeviceOptions;

#[derive(Parser)]
#[command(name = "tdx-gcp-attestation")]
#[command(about = "Generate TDX attestation quote on Google Cloud")]
struct Args {
    /// Custom report data (64 bytes as hex string, optional)
    #[arg(long)]
    report_data: Option<String>,
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let args = Args::parse();
    let tdx = Tdx::new();

    let (quote, _var_data) = if let Some(report_data_hex) = args.report_data {
        // Parse report data from hex
        let report_data_hex = report_data_hex.strip_prefix("0x").unwrap_or(&report_data_hex);
        let report_data_vec = hex::decode(report_data_hex)?;

        if report_data_vec.len() != 64 {
            eprintln!("Error: report_data must be exactly 64 bytes");
            std::process::exit(1);
        }

        let mut report_data = [0u8; 64];
        report_data.copy_from_slice(&report_data_vec);

        let options = DeviceOptions {
            report_data: Some(report_data),
        };
        tdx.get_attestation_report_raw_with_options(options)?
    } else {
        tdx.get_attestation_report_raw()?
    };

    // Output raw quote bytes to stdout
    io::stdout().write_all(&quote)?;

    // Print info to stderr
    eprintln!("Generated TDX quote: {} bytes", quote.len());

    Ok(())
}
