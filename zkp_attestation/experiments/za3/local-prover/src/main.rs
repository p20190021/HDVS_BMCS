//! Genuine CPU/native-Gnark host. Original guest and attestation relation are unchanged.
use std::{env, fs, path::PathBuf, time::Instant};
use anyhow::{ensure, Result};
use sha2::{Digest, Sha256};
use serde_json::json;
use sp1_sdk::{blocking::{Prover, ProverClient, ProveRequest}, Elf, SP1Stdin, HashableKey, ProvingKey};
fn hex(b: &[u8]) -> String { b.iter().map(|v| format!("{v:02x}")).collect() }
fn hash(b: &[u8]) -> String { hex(&Sha256::digest(b)) }
fn main() -> Result<()> {
    tracing_subscriber::fmt().with_env_filter(tracing_subscriber::EnvFilter::from_default_env()).init();
    let args: Vec<_> = env::args().collect();
    ensure!(args.len()==6, "usage: MODE ELF INPUT_ABI EXPECTED_JOURNAL NEW_OUTPUT_DIR; MODE=check|prove");
    let mode=&args[1]; ensure!(mode=="check" || mode=="prove", "invalid mode");
    ensure!(env::var("SP1_CIRCUIT_MODE").as_deref()==Ok("release"), "production circuit mode required");
    ensure!(env::var("SP1_PROVER").as_deref()==Ok("cpu"), "explicit CPU environment required");
    for k in ["SP1_DEV_MODE", "DEV_MODE", "SP1_SKIP_VERIFY", "SP1_MOCK"] { ensure!(env::var_os(k).is_none(), "forbidden setting {k}"); }
    let bytes=fs::read(&args[2])?; let input=fs::read(&args[3])?; let expected=fs::read(&args[4])?;
    ensure!(hash(&bytes)=="5e0f43c66a46442c20d094fe3afa1a6519811e0e808da868831a9cca71593413", "ELF identity mismatch");
    let out=PathBuf::from(&args[5]); ensure!(!out.exists(), "refusing to overwrite output"); fs::create_dir_all(&out)?;
    let elf=Elf::Static(Box::leak(bytes.clone().into_boxed_slice()));
    let setup_start=Instant::now();
    let client=ProverClient::builder().cpu().build();
    let pk=client.setup(elf.clone())?; let vk=pk.verifying_key(); let id=vk.bytes32();
    ensure!(id=="0x00643c7149cf335e7ec9d3f3301e69658a7f0ef2bc7546509c257ed8809f28e1", "program VK mismatch: {id}");
    let setup_seconds=setup_start.elapsed().as_secs_f64();
    let mut stdin=SP1Stdin::new(); stdin.write_vec(input.clone());
    let t=Instant::now(); let (journal,report)=client.execute(elf,stdin.clone()).cycle_limit(600_000_000).run()?;
    let execution_seconds=t.elapsed().as_secs_f64();
    ensure!(journal.as_slice()==expected, "execution journal mismatch");
    fs::write(out.join("execution.journal.abi"), journal.as_slice())?;
    fs::write(out.join("execution_report.txt"), format!("{report:?}\n{report}"))?;
    let mut metadata=json!({"sdk":"6.1.0","backend":"explicit local CPU","native_gnark":true,"production_mode":true,"mode":mode,"elf_sha256":hash(&bytes),"input_sha256":hash(&input),"program_vk":id,"setup_seconds":setup_seconds,"execution_seconds":execution_seconds,"instructions":report.total_instruction_count(),"journal_bytes":expected.len(),"journal_sha256":hash(&expected),"execution_matches_expected":true,"proof_generated":false});
    fs::write(out.join("metadata.json"),serde_json::to_vec_pretty(&metadata)?)?;
    println!("ZA3_COMPATIBILITY_CHECK {}",metadata);
    if mode=="check" { return Ok(()); }
    ensure!(env::var_os("SP1_GROTH16_CIRCUIT_PATH").is_some(), "dedicated production parameter path required");
    println!("ZA3_PROVING_START"); let start=Instant::now();
    let proof=client.prove(&pk,stdin).groth16().run()?;
    let proving_seconds=start.elapsed().as_secs_f64();
    proof.save(out.join("proof.sdk.bin"))?;
    ensure!(proof.public_values.as_slice()==expected, "proved journal mismatch");
    let start=Instant::now(); client.verify(&proof,&vk,None)?;
    let verification_seconds=start.elapsed().as_secs_f64(); let evm=proof.bytes();
    ensure!(evm.len()>=4 && hex(&evm[..4])=="4388a21c", "unexpected EVM selector");
    fs::write(out.join("proof.evm.bin"),&evm)?; fs::write(out.join("journal.abi"),proof.public_values.as_slice())?;
    metadata["proof_generated"]=json!(true); metadata["sdk_verified"]=json!(true);
    metadata["proving_seconds_combined"]=json!(proving_seconds); metadata["sdk_verification_seconds"]=json!(verification_seconds);
    metadata["proof_bytes"]=json!(evm.len()); metadata["proof_sha256"]=json!(hash(&evm)); metadata["selector"]=json!(hex(&evm[..4]));
    fs::write(out.join("metadata.json"),serde_json::to_vec_pretty(&metadata)?)?;
    fs::write(out.join("onchain_proof.json"),serde_json::to_vec_pretty(&json!({"onchain_proof":format!("0x{}",hex(&evm)),"journal":format!("0x{}",hex(proof.public_values.as_slice())),"program_vk":id,"sdk":"6.1.0"}))?)?;
    println!("ZA3_PROVING_COMPLETE {}",metadata); Ok(())
}
