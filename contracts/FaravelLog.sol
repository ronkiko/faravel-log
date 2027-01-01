// SPDX-License-Identifier: MIT
pragma solidity 0.8.35;

/// A commitment journal, not an assertion of event truth or actor identity.
/// No owner, payable functions, external calls, upgrades or deletion.
contract FaravelLog {
    mapping(bytes32 => uint256) public recordedAt;
    event Recorded(bytes32 indexed commitment);

    function record(bytes32 commitment) external {
        require(commitment != bytes32(0), "empty");
        require(recordedAt[commitment] == 0, "already recorded");
        recordedAt[commitment] = block.timestamp;
        emit Recorded(commitment);
    }
}
