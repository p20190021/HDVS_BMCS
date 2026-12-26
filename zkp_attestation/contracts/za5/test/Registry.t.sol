// SPDX-License-Identifier: MIT
pragma solidity 0.8.27;
import {EnclaveRegistry} from "../src/EnclaveRegistry.sol";
import {HistoricalKeyCodec} from "../src/HistoricalKeyCodec.sol";
import {SimulatedEnclaveRegistry} from "../src/SimulatedEnclaveRegistry.sol";
import {INitroEnclaveVerifier,VerifierJournal,VerificationResult,ZkCoProcessorType} from "automata/INitroEnclaveVerifier.sol";

interface Vm {
    function expectRevert(bytes4) external;
    function expectRevert(bytes calldata) external;
    function warp(uint256) external;
    function addr(uint256) external returns(address);
    function sign(uint256,bytes32) external returns(uint8,bytes32,bytes32);
}

/// UNIT FIXTURE ONLY: never presented as genuine attestation verification.
contract ReturnedJournalFixture {
    VerificationResult public outcome;
    bool public changeReturn;
    function setOutcome(VerificationResult result) external {outcome=result;}
    function setChangeReturn() external {changeReturn=true;}
    function verifyWithProgramId(bytes calldata journal,ZkCoProcessorType copro,bytes32 guest,bytes calldata) external view returns (VerifierJournal memory j) {
        require(copro==ZkCoProcessorType.Succinct && guest==bytes32(uint256(1)));
        j=abi.decode(journal,(VerifierJournal));j.result=outcome;
        if(changeReturn)j.publicKey=bytes("wrong-key");
    }
}
contract CodecHarness {
    function decode(bytes calldata key) external pure returns(address) {return HistoricalKeyCodec.decode(key);}
}
contract RegistryTest {
    Vm constant vm=Vm(address(uint160(uint256(keccak256("hevm cheat code")))));
    address constant HISTORICAL=0x152F094DAc2206b371F267ab92105Afd92af39f9;
    string constant KEY="PublicKey(402ba755a3c54c9e77d97eb3f05f5b8227722ff861e4ec57b175f4cbcea5a4c454d47a8c1f78df491753b914b1178335cc42d5e32fc728d992a0d33736bc173e)";
    ReturnedJournalFixture fixture;
    EnclaveRegistry registry;
    CodecHarness codec;
    bytes journal;
    function setUp() public {
        vm.warp(1723799509);
        fixture=new ReturnedJournalFixture();codec=new CodecHarness();
        VerifierJournal memory j;j.publicKey=bytes(KEY);j.timestamp=1723799509167;
        journal=abi.encode(j);
        registry=new EnclaveRegistry(INitroEnclaveVerifier(address(fixture)),bytes32(uint256(1)),keccak256(journal));
    }
    function testHistoricalCodecDerivesActualAddress() public view {require(codec.decode(bytes(KEY))==HISTORICAL);}
    function testCodecRejectsMalformedLengthAndPrefix() public {
        vm.expectRevert(HistoricalKeyCodec.UnsupportedKeyEncoding.selector);codec.decode(bytes("short"));
        bytes memory k=bytes(KEY);k[0]="p";
        vm.expectRevert(HistoricalKeyCodec.UnsupportedKeyEncoding.selector);codec.decode(k);
    }
    function testCodecRejectsUnsupportedHex() public {
        bytes memory k=bytes(KEY);k[12]="A";
        vm.expectRevert(HistoricalKeyCodec.UnsupportedKeyEncoding.selector);codec.decode(k);
    }
    function testCodecRejectsOffCurvePoint() public {
        bytes memory k=bytes(KEY);for(uint256 i=10;i<138;++i)k[i]="0";
        vm.expectRevert(HistoricalKeyCodec.InvalidSecp256k1Point.selector);codec.decode(k);
    }
    function testCodecRejectsOutOfRangePoint() public {
        bytes memory k=bytes(KEY);for(uint256 i=10;i<74;++i)k[i]="f";
        vm.expectRevert(HistoricalKeyCodec.InvalidSecp256k1Point.selector);codec.decode(k);
    }
    function testVerifiedReturnedKeyIsStoredButNotAuthorized() public {
        require(registry.registerHistorical(journal,hex"01")==HISTORICAL);
        (address signer,uint64 t,uint64 at,bytes32 kh,bytes32 jh)=registry.registration();
        require(signer==HISTORICAL && t==1723799509167 && at==1723799509 && kh==keccak256(bytes(KEY)) && jh==keccak256(journal));
        require(registry.isHistoricalIdentity(HISTORICAL) && !registry.isHistoricalIdentity(address(99)));
        require(!registry.isAuthorizedSigner(HISTORICAL) && !registry.isHardwareAuthorizedSigner(HISTORICAL));
    }
    function testNonSuccessResultRollsBackAndAllowsLaterSuccess() public {
        fixture.setOutcome(VerificationResult.InvalidTimestamp);
        vm.expectRevert(abi.encodeWithSelector(EnclaveRegistry.AttestationNotSuccessful.selector,VerificationResult.InvalidTimestamp));
        registry.registerHistorical(journal,hex"01");require(!registry.recorded());
        fixture.setOutcome(VerificationResult.Success);registry.registerHistorical(journal,hex"01");
    }
    function testReturnedKeyCannotDifferFromVerifiedInput() public {
        fixture.setChangeReturn();vm.expectRevert(EnclaveRegistry.ReturnedJournalMismatch.selector);
        registry.registerHistorical(journal,hex"01");require(!registry.recorded());
    }
    function testReplayCannotChangeRegistrationTime() public {
        registry.registerHistorical(journal,hex"01");vm.warp(1723799609);
        vm.expectRevert(EnclaveRegistry.AlreadyRegistered.selector);registry.registerHistorical(journal,hex"01");
        (,,uint64 at,,)=registry.registration();require(at==1723799509);
    }
    function testDifferentHistoricalDocumentIsNotAdmitted() public {
        VerifierJournal memory j=abi.decode(journal,(VerifierJournal));j.nonce=hex"02";
        vm.expectRevert(EnclaveRegistry.UnexpectedHistoricalJournal.selector);registry.registerHistorical(abi.encode(j),hex"01");
        require(!registry.recorded());
    }
    function testNoExternalSignerSubstitutionSelector() public {
        (bool ok,)=address(registry).call(abi.encodeWithSignature("registerHistorical(bytes,bytes,address)",journal,hex"01",address(99)));
        require(!ok && !registry.recorded());
    }
    function signature(uint256 key,bytes32 digest) internal returns(bytes memory) {
        (uint8 v,bytes32 r,bytes32 s)=vm.sign(key,digest);return abi.encodePacked(r,s,v);
    }
    function testSimulatedEnrollmentIsSeparateAndNeverHardware() public {
        SimulatedEnclaveRegistry sim=new SimulatedEnclaveRegistry(vm.addr(123));
        address signer=vm.addr(456);bytes32 nonce=bytes32(uint256(7));uint64 expiry=1723800000;
        bytes32 digest=sim.enrollmentDigest(signer,nonce,expiry);
        sim.registerSimulated(signer,nonce,expiry,signature(456,digest),signature(123,digest));
        require(sim.isAuthorizedSigner(signer) && !sim.isHardwareAuthorizedSigner(signer));
        require(!registry.isAuthorizedSigner(signer) && registry.MODE()!=sim.MODE());
        registry.registerHistorical(journal,hex"01");require(registry.isHistoricalIdentity(HISTORICAL));
    }
    function testSimulationRejectsWrongPossession() public {
        SimulatedEnclaveRegistry sim=new SimulatedEnclaveRegistry(vm.addr(123));address signer=vm.addr(456);
        bytes32 digest=sim.enrollmentDigest(signer,bytes32(uint256(7)),1723800000);
        bytes memory bad=signature(789,digest);bytes memory auth=signature(123,digest);
        vm.expectRevert(SimulatedEnclaveRegistry.InvalidSignature.selector);sim.registerSimulated(signer,bytes32(uint256(7)),1723800000,bad,auth);
    }
    function testSimulationRejectsWrongAuthority() public {
        SimulatedEnclaveRegistry sim=new SimulatedEnclaveRegistry(vm.addr(123));address signer=vm.addr(456);
        bytes32 digest=sim.enrollmentDigest(signer,bytes32(uint256(7)),1723800000);
        bytes memory pop=signature(456,digest);bytes memory bad=signature(789,digest);
        vm.expectRevert(SimulatedEnclaveRegistry.InvalidSignature.selector);sim.registerSimulated(signer,bytes32(uint256(7)),1723800000,pop,bad);
    }
    function testSimulationRejectsCrossRegistryAndReplay() public {
        SimulatedEnclaveRegistry one=new SimulatedEnclaveRegistry(vm.addr(123));
        SimulatedEnclaveRegistry two=new SimulatedEnclaveRegistry(vm.addr(123));address signer=vm.addr(456);
        bytes32 nonce=bytes32(uint256(7));uint64 expiry=1723800000;bytes32 digest=one.enrollmentDigest(signer,nonce,expiry);
        bytes memory pop=signature(456,digest);bytes memory auth=signature(123,digest);
        vm.expectRevert(SimulatedEnclaveRegistry.InvalidSignature.selector);two.registerSimulated(signer,nonce,expiry,pop,auth);
        one.registerSimulated(signer,nonce,expiry,pop,auth);
        vm.expectRevert(SimulatedEnclaveRegistry.InvalidEnrollment.selector);one.registerSimulated(signer,nonce,expiry,pop,auth);
        vm.warp(expiry);require(!one.isAuthorizedSigner(signer));
    }
}
