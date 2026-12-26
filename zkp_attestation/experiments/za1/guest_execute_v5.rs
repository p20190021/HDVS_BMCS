//! Historical SDK5 setup/execution only: no proof generation or verification.
use std::{env,fs,path::PathBuf,time::Instant};
use sp1_sdk::{Prover,ProverClient,SP1Stdin,HashableKey};
use aws_nitro_enclave_attestation_verifier::stub::VerifierJournal;
use x509_verifier_rust_crypto::sha256;
use serde_json::json;
fn hex(b:&[u8])->String{b.iter().map(|x|format!("{x:02x}")).collect()}
fn main()->anyhow::Result<()>{
    let a:Vec<_>=env::args().collect();anyhow::ensure!(a.len()==5,"guest-execute-v5 ELF INPUT_ABI OUT_DIR NAME");
    let elf=fs::read(&a[1])?;let input=fs::read(&a[2])?;let out=PathBuf::from(&a[3]);fs::create_dir_all(&out)?;
    let init=Instant::now();let client=ProverClient::builder().cpu().build();let (_pk,vk)=client.setup(&elf);
    let setup_seconds=init.elapsed().as_secs_f64();let mut stdin=SP1Stdin::new();stdin.write_vec(input.clone());
    let t=Instant::now();let (pv,report)=client.execute(&elf,&stdin).cycle_limit(600_000_000).run()?;
    let elapsed=t.elapsed().as_secs_f64();let journal=VerifierJournal::decode(pv.as_slice())?;
    fs::write(out.join(format!("{}.guest.journal.abi",a[4])),pv.as_slice())?;
    fs::write(out.join(format!("{}.execution-report.txt",a[4])),format!("{report:?}\n{report}"))?;
    fs::write(out.join(format!("{}.verification-key.json",a[4])),serde_json::to_vec_pretty(&vk)?)?;
    let data=json!({"sdk":"5.2.3","circuit_version":"v5.0.0","mode":"genuine CPU client; setup/execute only","elf":a[1],"elf_sha256":hex(sha256(&elf).as_slice()),"program_vk":vk.bytes32(),
      "setup_seconds":setup_seconds,"execution_seconds":elapsed,"instruction_count":report.total_instruction_count(),"syscall_count":report.total_syscall_count(),
      "input_sha256":hex(sha256(&input).as_slice()),"journal_length":pv.as_slice().len(),"journal_sha256":hex(sha256(pv.as_slice()).as_slice()),"journal":journal,"proof_generated":false,"zkp_authenticated_output":false});
    fs::write(out.join(format!("{}.guest.json",a[4])),serde_json::to_vec_pretty(&data)?)?;
    println!("{}",serde_json::to_string_pretty(&data)?);Ok(())
}
