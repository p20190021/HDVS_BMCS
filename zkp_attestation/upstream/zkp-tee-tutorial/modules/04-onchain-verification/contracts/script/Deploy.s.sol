// SPDX-License-Identifier: MIT
pragma solidity ^0.8.20;

import "forge-std/Script.sol";
import "../src/TEEVerifier.sol";

contract DeployScript is Script {
    // Base Sepolia SP1 Groth16 Verifier Gateway
    address constant SP1_VERIFIER_GATEWAY = 0x397A5f7f3dBd538f23DE225B51f532c34448dA9B;

    function run() external {
        // Load PROGRAM_VKEY from environment
        bytes32 programVkey = vm.envBytes32("PROGRAM_VKEY");

        vm.startBroadcast();

        TEEVerifier verifier = new TEEVerifier(SP1_VERIFIER_GATEWAY, programVkey);

        console.log("TEEVerifier deployed at:", address(verifier));

        vm.stopBroadcast();
    }
}
