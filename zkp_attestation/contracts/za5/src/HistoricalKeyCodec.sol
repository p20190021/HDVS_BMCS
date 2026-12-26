// SPDX-License-Identifier: MIT
pragma solidity 0.8.27;

/// Sample-specific codec. This is not the future production enclave key format.
library HistoricalKeyCodec {
    error UnsupportedKeyEncoding();
    error InvalidSecp256k1Point();
    uint256 internal constant P = 0xfffffffffffffffffffffffffffffffffffffffffffffffffffffffefffffc2f;

    function nibble(uint8 c) private pure returns (uint256) {
        if (c >= 48 && c <= 57) return c - 48;
        if (c >= 97 && c <= 102) return c - 87;
        revert UnsupportedKeyEncoding();
    }

    function decode(bytes memory key) internal pure returns (address signer) {
        bytes memory prefix = bytes("PublicKey(");
        if (key.length != 139 || key[138] != bytes1(")")) revert UnsupportedKeyEncoding();
        for (uint256 i; i < 10; ++i) {
            if (key[i] != prefix[i]) revert UnsupportedKeyEncoding();
        }
        uint256 x;
        uint256 y;
        for (uint256 i; i < 32; ++i) {
            x |= ((nibble(uint8(key[10 + 2*i])) << 4) | nibble(uint8(key[11 + 2*i]))) << (8*i);
            y |= ((nibble(uint8(key[74 + 2*i])) << 4) | nibble(uint8(key[75 + 2*i]))) << (8*i);
        }
        if (x >= P || y >= P || mulmod(y,y,P) != addmod(mulmod(mulmod(x,x,P),x,P),7,P)) {
            revert InvalidSecp256k1Point();
        }
        // abi.encodePacked(uint256,uint256) gives canonical big-endian x || y.
        signer = address(uint160(uint256(keccak256(abi.encodePacked(x,y)))));
        if (signer == address(0)) revert InvalidSecp256k1Point();
    }
}
