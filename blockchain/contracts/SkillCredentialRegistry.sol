// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;

/// @title SkillCredentialRegistry
/// @notice Anchors privacy-preserving commitments of TuniSkill micro-credentials.
/// @dev Only a salted bytes32 commitment and a schema hash are stored. No name, email,
///      repository content or assessment detail ever reaches the chain.
contract SkillCredentialRegistry {
    struct Record {
        address issuer;
        uint64 issuedAt;
        bool revoked;
        bytes32 schemaHash;
    }

    address public immutable owner;
    mapping(address => bool) public isIssuer;
    mapping(bytes32 => Record) private records;
    uint256 public totalAnchored;

    event IssuerUpdated(address indexed issuer, bool allowed);
    event CredentialAnchored(bytes32 indexed commitment, address indexed issuer, bytes32 schemaHash);
    event CredentialRevoked(bytes32 indexed commitment, address indexed by);

    error NotOwner();
    error NotIssuer();
    error ZeroCommitment();
    error AlreadyAnchored(bytes32 commitment);
    error UnknownCommitment(bytes32 commitment);
    error AlreadyRevoked(bytes32 commitment);

    modifier onlyOwner() {
        if (msg.sender != owner) revert NotOwner();
        _;
    }

    constructor() {
        owner = msg.sender;
        isIssuer[msg.sender] = true;
        emit IssuerUpdated(msg.sender, true);
    }

    function setIssuer(address issuer, bool allowed) external onlyOwner {
        isIssuer[issuer] = allowed;
        emit IssuerUpdated(issuer, allowed);
    }

    /// @notice Register a credential commitment. Duplicates are rejected.
    function anchor(bytes32 commitment, bytes32 schemaHash) external {
        if (!isIssuer[msg.sender]) revert NotIssuer();
        if (commitment == bytes32(0)) revert ZeroCommitment();
        if (records[commitment].issuer != address(0)) revert AlreadyAnchored(commitment);
        // casting to 'uint64' is safe because block timestamps stay below 2**64 for ~5e11 years
        // forge-lint: disable-next-line(unsafe-typecast)
        records[commitment] = Record(msg.sender, uint64(block.timestamp), false, schemaHash);
        totalAnchored += 1;
        emit CredentialAnchored(commitment, msg.sender, schemaHash);
    }

    /// @notice Revoke a credential; allowed for its issuer or the registry owner.
    function revoke(bytes32 commitment) external {
        Record storage record = records[commitment];
        if (record.issuer == address(0)) revert UnknownCommitment(commitment);
        if (msg.sender != record.issuer && msg.sender != owner) revert NotIssuer();
        if (record.revoked) revert AlreadyRevoked(commitment);
        record.revoked = true;
        emit CredentialRevoked(commitment, msg.sender);
    }

    /// @notice Independent verification entry point.
    function verify(bytes32 commitment)
        external
        view
        returns (bool exists, address issuer, uint64 issuedAt, bool revoked, bytes32 schemaHash)
    {
        Record memory r = records[commitment];
        return (r.issuer != address(0), r.issuer, r.issuedAt, r.revoked, r.schemaHash);
    }
}
