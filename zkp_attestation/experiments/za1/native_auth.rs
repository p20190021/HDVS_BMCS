//! Read-only native diagnostic host: invokes unchanged upstream authentication.
//! No SP1 prover, proof verification, network proving or application registration.
use std::{env, fs, path::PathBuf};
use aws_nitro_enclave_attestation_verifier::{AttestationReport, CoseSign1, verify_attestation_report, stub::VerifierInput};
use x509_verifier_rust_crypto::{sha256, SigAlgo};
use serde_json::json;

fn hex(b: &[u8]) -> String { b.iter().map(|v|format!("{v:02x}")).collect() }
fn main() -> anyhow::Result<()> {
    let started=std::time::Instant::now();
    let args:Vec<_>=env::args().collect();
    anyhow::ensure!(args.len()==5,"native-auth REPORT ROOT_DER OUT_DIR TRUSTED_PREFIX");
    let report_path=PathBuf::from(&args[1]); let raw=fs::read(&report_path)?;
    let root=fs::read(&args[2])?;let output=PathBuf::from(&args[3]);fs::create_dir_all(&output)?;
    let prefix:u8=args[4].parse()?;
    let parsed=AttestationReport::parse(&raw)?;let doc=parsed.doc();let chain=parsed.cert_chain()?;
    let chain_ok=chain.verify_chain(0)?;
    let trusted_root_ok=chain.root().digest()==sha256(&root);
    let validity=chain.check_valid(doc.timestamp/1000);
    let cose=CoseSign1::from_bytes(&raw)?;
    let signature_ok=cose.verify_signature(SigAlgo::EcdsaSHA384,chain.leaf_pubkey())?;
    let complete_auth=parsed.authenticate(0,doc.timestamp/1000);
    let input=VerifierInput{trustedCertsPrefixLen:prefix,attestationReport:raw.clone().into()};
    let journal=verify_attestation_report(&input)?;
    let input_bytes=input.encode();let journal_bytes=journal.encode();
    let stem=report_path.file_stem().unwrap().to_string_lossy();
    fs::write(output.join(format!("{stem}.input.prefix{prefix}.abi")),&input_bytes)?;
    fs::write(output.join(format!("{stem}.native.prefix{prefix}.journal.abi")),&journal_bytes)?;
    let certs:Vec<_>=chain.certs.iter().map(|c|json!({"sha256_der":hex(c.digest().as_slice()),"validity":format!("{:?}",c.validity()),"subject":c.raw.subject().to_string(),"issuer":c.raw.issuer().to_string(),"key_algorithm":format!("{:?}",c.pubkey_algo())})).collect();
    let pcrs:Vec<_>=doc.pcrs.iter().map(|(i,v)|json!({"index":i,"hex":hex(v.as_ref())})).collect();
    let result=json!({"native_authentication_and_encoding_seconds":started.elapsed().as_secs_f64(),"report":report_path,"size":raw.len(),"sha256":hex(sha256(&raw).as_slice()),"timestamp_ms":doc.timestamp,
        "parse_success":true,"chain_signature_authentication_prefix0":chain_ok,"trusted_root_sha256":hex(sha256(&root).as_slice()),"trusted_root_matches":trusted_root_ok,
        "hardware_attestation_signature_valid":signature_ok,"certificate_validity_at_document_time":validity.is_ok(),"certificate_validity_error":validity.err().map(|e|e.to_string()),"upstream_authenticate_prefix0_success":complete_auth.is_ok(),
        "certificates":certs,"pcrs":pcrs,"public_key_hex":doc.public_key.as_ref().map(|x|hex(x)),"public_key_length":doc.public_key.as_ref().map(|x|x.len()).unwrap_or(0),
        "nonce_hex":doc.nonce.as_ref().map(|x|hex(x)),"user_data_hex":doc.user_data.as_ref().map(|x|hex(x)),
        "trusted_prefix_for_journal":prefix,"native_journal":journal,"native_journal_sha256":hex(sha256(&journal_bytes).as_slice()),"native_journal_size":journal_bytes.len(),
        "input_sha256":hex(sha256(&input_bytes).as_slice()),"application_policy_accepted":false,
        "application_policy_reason":if doc.public_key.is_none(){"No signing key; not our adjudication application"}else{"Not our adjudication application; PCR0/1/2 require approved nonzero values"},
        "proof_generated":false,"zkp_public_output_authenticated":false});
    fs::write(output.join(format!("{stem}.native.prefix{prefix}.json")),serde_json::to_vec_pretty(&result)?)?;
    println!("{}",serde_json::to_string_pretty(&result)?);
    anyhow::ensure!(chain_ok && trusted_root_ok && signature_ok && complete_auth.is_ok(),"native authentication failed");
    Ok(())
}
