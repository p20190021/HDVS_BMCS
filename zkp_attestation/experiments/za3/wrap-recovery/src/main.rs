//! Recover only official Groth16 wrapping from the original retained Gnark witness.
use std::{env,fs,path::Path,time::Instant};
use anyhow::{ensure,Result};
use sha2::{Digest,Sha256};
use serde_json::json;
use sp1_sdk::{blocking::{Prover,ProverClient},Elf,HashableKey,ProvingKey,SP1Proof,SP1ProofWithPublicValues,SP1PublicValues,SP1_CIRCUIT_VERSION};
use sp1_recursion_gnark_ffi::{ffi::prove_groth16_bn254,Groth16Bn254Proof,Groth16Bn254Prover};
fn hex(b:&[u8])->String {b.iter().map(|v|format!("{v:02x}")).collect()}
fn hash(b:&[u8])->String {hex(&Sha256::digest(b))}
fn main()->Result<()> {
 let a:Vec<_>=env::args().collect();ensure!(a.len()==6,"MODE PARAMETERS WITNESS ELF OUTPUT; wrap|verify");
 ensure!(env::var("SP1_PROVER").as_deref()==Ok("cpu") && env::var("SP1_CIRCUIT_MODE").as_deref()==Ok("release"),"CPU production mode required");
 for k in ["SP1_DEV_MODE","DEV_MODE","SP1_SKIP_VERIFY","SP1_MOCK","WITHOUT_VK_VERIFICATION"] {ensure!(env::var_os(k).is_none(),"forbidden setting {k}");}
 let witness=fs::read(&a[3])?;ensure!(hash(&witness)=="b966e3078b43bbee4354a3d7dd5364768b496fef94174b1c51e772f35f58372a","retained witness identity");
 let out=Path::new(&a[5]);
 let vkhash=Groth16Bn254Prover::get_vkey_hash(Path::new(&a[2]));
 ensure!(hex(&vkhash)=="4388a21c687fdd5f218d7e3d13190cac4c5355818d3605fd5fb811df468ee696","production Groth16 VK identity");
 if a[1]=="wrap" {
  ensure!(!out.exists(),"refusing existing output");fs::create_dir_all(out)?;
  fs::write(out.join("recovery_start.json"),serde_json::to_vec_pretty(&json!({"source":"original worker-bounded Gnark witness","witness_sha256":hash(&witness),"witness_bytes":witness.len(),"sdk":"6.1.0","circuit_version":SP1_CIRCUIT_VERSION,"only_groth16_wrapping":true,"proof_generated":false}))?)?;
  let t=Instant::now();let mut p=prove_groth16_bn254(&a[2],&a[3]);let seconds=t.elapsed().as_secs_f64();
  p.groth16_vkey_hash=vkhash;
  let w:serde_json::Value=serde_json::from_slice(&witness)?;
  for (i,k) in ["vkey_hash","committed_values_digest","exit_code","vk_root","proof_nonce"].iter().enumerate() {ensure!(w[*k].as_str()==Some(p.public_inputs[i].as_str()),"wrapping public input mismatch: {k}");}
  fs::write(out.join("groth16.native.json"),serde_json::to_vec_pretty(&p)?)?;
  fs::write(out.join("wrapping_result.json"),serde_json::to_vec_pretty(&json!({"official_native_wrapping_returned":true,"wrapping_seconds":seconds,"witness_sha256":hash(&witness),"sdk_verification_pending":true}))?)?;
  println!("WRAPPING_COMPLETE {seconds}");
 } else {
  ensure!(a[1]=="verify","invalid mode");ensure!(!out.join("proof.sdk.bin").exists(),"refuse overwriting verified export");
  let p:Groth16Bn254Proof=serde_json::from_slice(&fs::read(out.join("groth16.native.json"))?)?;
  ensure!(p.groth16_vkey_hash==vkhash,"wrapping VK changed");
  let elf=fs::read(&a[4])?;ensure!(hash(&elf)=="5e0f43c66a46442c20d094fe3afa1a6519811e0e808da868831a9cca71593413","original ELF identity");
  let root=out.parent().unwrap().parent().unwrap().parent().unwrap();
  let journal=fs::read(root.join("artifacts/za1/native/attestation_1.native.prefix1.journal.abi"))?;
  ensure!(hash(&journal)=="d6f21bf05343cff1d3ea5f7043bd113d653a59ddda0ba810d258821a5b2ac5f1","original journal identity");
  let setup=Instant::now();let client=ProverClient::builder().cpu().build();let pk=client.setup(Elf::Static(Box::leak(elf.into_boxed_slice())))?;
  let vk=pk.verifying_key();let id=vk.bytes32();ensure!(id=="0x00643c7149cf335e7ec9d3f3301e69658a7f0ef2bc7546509c257ed8809f28e1","original guest VK identity");let setup_seconds=setup.elapsed().as_secs_f64();
  let proof=SP1ProofWithPublicValues::new(SP1Proof::Groth16(p),SP1PublicValues::from(journal.as_slice()),SP1_CIRCUIT_VERSION.to_string());
  let t=Instant::now();client.verify(&proof,&vk,None)?;let verification_seconds=t.elapsed().as_secs_f64();
  let evm=proof.bytes();ensure!(evm[..4]==vkhash[..4],"selector mismatch");
  proof.save(out.join("proof.sdk.bin"))?;fs::write(out.join("proof.evm.bin"),&evm)?;fs::write(out.join("journal.abi"),&journal)?;
  fs::write(out.join("metadata.json"),serde_json::to_vec_pretty(&json!({"sdk":"6.1.0","circuit_version":SP1_CIRCUIT_VERSION,"backend":"local CPU, recovered official native Gnark witness","native_gnark":true,"production_mode":true,"program_vk":id,"elf_sha256":"5e0f43c66a46442c20d094fe3afa1a6519811e0e808da868831a9cca71593413","input_sha256":"2e35545ebe87494d6fc8f8bdf9f92913162457b5cf1463bb739a4e49a55325c6","journal_sha256":hash(&journal),"journal_bytes":journal.len(),"proof_bytes":evm.len(),"proof_sha256":hash(&evm),"selector":hex(&evm[..4]),"proof_generated":true,"sdk_verified":true,"setup_seconds":setup_seconds,"sdk_verification_seconds":verification_seconds,"witness_sha256":hash(&witness),"proving_seconds_combined":null,"timing_note":"Recovered multi-process experiment; see original attempt and wrapping_result.json. No continuous successful end-to-end timer exists."}))?)?;
  println!("SDK_VERIFICATION_COMPLETE {verification_seconds}");
 }
 Ok(())
}
