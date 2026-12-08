// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;

import {SkillCredentialRegistry} from "../contracts/SkillCredentialRegistry.sol";

/// Minimal Foundry cheatcode interface (no forge-std dependency needed).
interface Vm {
    function prank(address) external;
    function expectRevert(bytes calldata) external;
    function warp(uint256) external;
}

contract SkillCredentialRegistryTest {
    Vm constant vm = Vm(address(uint160(uint256(keccak256("hevm cheat code")))));
    SkillCredentialRegistry registry;
    bytes32 constant C = keccak256("commitment-1");
    bytes32 constant SCHEMA = keccak256("TuniSkillCompetencyCredential/v1");
    address constant STRANGER = address(0xBEEF);

    function setUp() public {
        registry = new SkillCredentialRegistry();
    }

    function test_DeployerIsOwnerAndIssuer() public view {
        require(registry.owner() == address(this), "owner");
        require(registry.isIssuer(address(this)), "issuer");
    }

    function test_AnchorAndVerify() public {
        vm.warp(1_800_000_000);
        registry.anchor(C, SCHEMA);
        (bool exists, address issuer, uint64 issuedAt, bool revoked, bytes32 schema) = registry.verify(C);
        require(exists && issuer == address(this) && !revoked, "record");
        require(issuedAt == 1_800_000_000 && schema == SCHEMA, "metadata");
        require(registry.totalAnchored() == 1, "count");
    }

    function test_UnknownCommitmentDoesNotExist() public view {
        (bool exists,,,,) = registry.verify(keccak256("nope"));
        require(!exists, "should not exist");
    }

    function test_RevertWhen_DuplicateAnchor() public {
        registry.anchor(C, SCHEMA);
        vm.expectRevert(abi.encodeWithSelector(SkillCredentialRegistry.AlreadyAnchored.selector, C));
        registry.anchor(C, SCHEMA);
    }

    function test_RevertWhen_ZeroCommitment() public {
        vm.expectRevert(abi.encodeWithSelector(SkillCredentialRegistry.ZeroCommitment.selector));
        registry.anchor(bytes32(0), SCHEMA);
    }

    function test_RevertWhen_NotIssuer() public {
        vm.prank(STRANGER);
        vm.expectRevert(abi.encodeWithSelector(SkillCredentialRegistry.NotIssuer.selector));
        registry.anchor(C, SCHEMA);
    }

    function test_OwnerCanAuthorizeIssuer() public {
        registry.setIssuer(STRANGER, true);
        vm.prank(STRANGER);
        registry.anchor(C, SCHEMA);
        (, address issuer,,,) = registry.verify(C);
        require(issuer == STRANGER, "issuer");
    }

    function test_RevertWhen_NonOwnerSetsIssuer() public {
        vm.prank(STRANGER);
        vm.expectRevert(abi.encodeWithSelector(SkillCredentialRegistry.NotOwner.selector));
        registry.setIssuer(STRANGER, true);
    }

    function test_Revoke() public {
        registry.anchor(C, SCHEMA);
        registry.revoke(C);
        (,,, bool revoked,) = registry.verify(C);
        require(revoked, "revoked");
        vm.expectRevert(abi.encodeWithSelector(SkillCredentialRegistry.AlreadyRevoked.selector, C));
        registry.revoke(C);
    }

    function test_RevertWhen_StrangerRevokes() public {
        registry.anchor(C, SCHEMA);
        vm.prank(STRANGER);
        vm.expectRevert(abi.encodeWithSelector(SkillCredentialRegistry.NotIssuer.selector));
        registry.revoke(C);
    }
}
