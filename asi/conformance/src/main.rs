//! ASI Chain conformance vector generator.
//!
//! This binary links the pinned `f1r3node-rust` crates directly. It does not
//! reimplement address derivation, deploy serialization, hashing or signature
//! verification: it calls the same functions the node calls.
//!
//! Output is JSON on stdout. The firmware and the emulator device tests consume
//! the same vectors from `common/tests/fixtures/asi/`.

use std::str::FromStr;

use bip32::{DerivationPath, XPrv};
use crypto::rust::hash::blake2b256::Blake2b256;
use crypto::rust::hash::sha_256::Sha256Hasher;
use crypto::rust::private_key::PrivateKey;
use crypto::rust::public_key::PublicKey;
use crypto::rust::signatures::secp256k1::Secp256k1;
use crypto::rust::signatures::signatures_alg::SignaturesAlg;
use crypto::rust::signatures::signed::{Signed, ToMessage};
use models::rust::casper::protocol::casper_message::DeployData;
use models::rust::deploy_request::DeployRequest;
use num_bigint::BigInt;
use prost::Message;
use rholang_parser::RholangParser;
use rholang::rust::interpreter::util::vault_address::VaultAddress;
use serde::Serialize;
use shared::rust::token_amount::TokenAmount;

const NODE_REVISION: &str = "ffa56387df1980434d0cd1f7576ca8e366de1881";
const NODE_TAG: &str = "dev (v0.4.46-canary.5970-40-gffa56387d)";

/// Unregistered placeholder. See `asi/docs/adr/0001-key-path-and-signing.md`.
/// It must never be coin type 60 or a value registered to another chain.
const ASI_COIN_TYPE: u32 = 9999;

/// Trezor's public test mnemonic. It is intentionally public and must never
/// hold funds.
const TEST_MNEMONIC: &str = "all all all all all all all all all all all all";

/// Public testnet shard ID (live `/api/status` and operator network notes,
/// 2026-12-02). The firmware allowlists it and displays "ASI shard root".
const TESTNET_SHARD_ID: &str = "root";
const TESTNET_MIN_PHLO_PRICE: u64 = 100_000_000_000;
const TESTNET_MAX_PHLO_LIMIT: i64 = 20_000_000;
const TESTNET_DECIMALS: u32 = 18;

#[derive(Serialize)]
struct Root {
    node_revision: String,
    node_tag: String,
    coin_type: u32,
    transfer_template: TransferTemplate,
    testnet: Testnet,
    self_test: SelfTest,
    addresses: Vec<AddressVector>,
    deploys: Vec<DeployVector>,
    transfer_amount_policy: Vec<AmountPolicyVector>,
    amount_literal_syntax: Vec<LiteralSyntaxVector>,
}

#[derive(Serialize)]
struct TransferTemplate {
    id: String,
    text: String,
    substitutions: Vec<String>,
}

#[derive(Serialize)]
struct LiteralSyntaxVector {
    decimal: String,
    plain_parses: bool,
    n_suffixed_parses: bool,
    note: String,
}

#[derive(Serialize)]
struct Testnet {
    network_id: String,
    shard_id: String,
    native_token_symbol: String,
    native_token_decimals: u32,
    min_phlo_price: String,
    max_phlo_limit: i64,
}

#[derive(Serialize)]
struct SelfTest {
    description: String,
    passed: bool,
    detail: String,
}

#[derive(Serialize)]
struct AddressVector {
    name: String,
    derivation_path: Option<String>,
    public_key_uncompressed_hex: String,
    public_key_compressed_hex: Option<String>,
    uncompressed_address: Option<String>,
    compressed_address: Option<String>,
    expected_uncompressed_address: Option<String>,
    matches_node_test_vector: Option<bool>,
    note: String,
}

#[derive(Serialize)]
struct DeployVector {
    name: String,
    term: String,
    timestamp: i64,
    phlo_price: String,
    phlo_limit: i64,
    valid_after_block_number: i64,
    shard_id: String,
    expiration_timestamp: Option<i64>,
    total_phlo_charge: String,
    deploy_amount_validation: Validation,
    serialized_hex: String,
    digest_hex: String,
    public_key_hex: String,
    signature_der_hex: String,
    deploy_id_hex: String,
    term_parses_with_node_parser: bool,
    signature_verified_by_node_code: bool,
    /// The exact body `POST /api/deploy` takes (`DeployRequest::from_signed`).
    http_request: serde_json::Value,
    note: String,
}

#[derive(Serialize)]
struct Validation {
    accepted: bool,
    reason: Option<String>,
}

#[derive(Serialize)]
struct AmountPolicyVector {
    amount: String,
    rholang_literal: String,
    accepted_by_static_vault_policy: bool,
    reason: Option<String>,
    note: String,
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    if args.get(1).map(String::as_str) == Some("verify") {
        let path = args.get(2).expect("usage: asi-conformance verify <requests.json>");
        std::process::exit(if verify_requests(path) { 0 } else { 1 });
    }

    let self_test = self_test();

    let addresses = address_vectors();
    let mut deploys = deploy_vectors();
    for deploy in &mut deploys {
        deploy.term_parses_with_node_parser = term_parses(&deploy.term);
    }
    let transfer_amount_policy = amount_policy_vectors();
    let amount_literal_syntax = literal_syntax_vectors();

    let root = Root {
        node_revision: NODE_REVISION.to_string(),
        node_tag: NODE_TAG.to_string(),
        coin_type: ASI_COIN_TYPE,
        transfer_template: TransferTemplate {
            id: TRANSFER_TEMPLATE_ID.to_string(),
            text: TRANSFER_TEMPLATE_V1.to_string(),
            substitutions: vec!["{FROM}".into(), "{TO}".into(), "{AMOUNT}".into()],
        },
        testnet: Testnet {
            network_id: "ASItestnet".to_string(),
            shard_id: TESTNET_SHARD_ID.to_string(),
            native_token_symbol: "ASI".to_string(),
            native_token_decimals: TESTNET_DECIMALS,
            min_phlo_price: TESTNET_MIN_PHLO_PRICE.to_string(),
            max_phlo_limit: TESTNET_MAX_PHLO_LIMIT,
        },
        self_test,
        addresses,
        deploys,
        transfer_amount_policy,
        amount_literal_syntax,
    };

    let json = serde_json::to_string_pretty(&root).unwrap();
    if std::env::args().any(|arg| arg == "--write") {
        let path = std::path::Path::new(env!("CARGO_MANIFEST_DIR"))
            .join("../../common/tests/fixtures/asi/vectors.json");
        std::fs::write(&path, format!("{json}\n")).unwrap();
        eprintln!("wrote {}", path.display());
    } else {
        println!("{json}");
    }
}

/// Replays the recorded vector that the node's own secp256k1 test pins. If this
/// fails, the harness is not using the code the node uses.
fn self_test() -> SelfTest {
    let key = hex::decode("54d4e576251b6c7b95af0349a5a31e583e982edeb9856a59bde14f6be5a302b3")
        .unwrap();
    let public = hex::decode(
        "0418a6b57c4aeee6c7e19e3ea25aa5bae270eca8580ee5e59c28921df743e416a316c55ed10c63b99a7c2705de0e0d3c52ad7f06144b7f6ed97d3a63b871ced6ff",
    )
    .unwrap();
    let digest = Sha256Hasher::hash(b"testing".to_vec());
    let expected = "304402207de566f205c191ef2df7c982f9aa41ed5d5df6651692540a3114be81cd280b9702203bcb8a9a30a0301c99a7f2826014652fc71e1369ddadcd5336c86c2533815f8c";

    let secp = Secp256k1;
    let derived = secp.to_public(&PrivateKey::from_bytes(&key)).bytes.to_vec();
    let signature = secp.sign(&digest, &key);
    let verified = secp.verify(&digest, &signature, &public);
    let passed = derived == public && hex::encode(&signature) == expected && verified;

    SelfTest {
        description: "node recorded secp256k1 vector: SHA-256(\"testing\") with key 54d4...02b3"
            .to_string(),
        passed,
        detail: if passed {
            "public key, DER signature and low-S verification match the recorded vector".to_string()
        } else {
            format!(
                "mismatch: derived_pk={} sig={} verified={}",
                hex::encode(derived),
                hex::encode(&signature),
                verified
            )
        },
    }
}

fn address_vectors() -> Vec<AddressVector> {
    let mut out = Vec::new();

    // Node test vectors from VaultAddressTest.rho. These keys are arbitrary
    // 65-byte strings, not curve points; address derivation only hashes bytes.
    let node_vectors = [
        (
            "node-test-all-zero",
            [0x00u8; 65],
            "1111WPpi6SB8FpNMtC9drZg3R8T1fH2BVyT52xPUXBbdKDfmskG1r",
        ),
        (
            "node-test-all-0x11",
            [0x11u8; 65],
            "1111pdZDG4MZ3eBfaipaD22VXmbFY6PW9ZdGDWdEcXZz4gGxTxgn9",
        ),
        (
            "node-test-all-0x22",
            [0x22u8; 65],
            "11112CXAkc8pV2AMHUSgHGbFkqovgyY9SRja4ZLSpRC9q7qYZx5SVc",
        ),
    ];

    for (name, key, expected) in node_vectors {
        out.push(address_vector(
            name.to_string(),
            None,
            key.to_vec(),
            Some(expected.to_string()),
            false,
        ));
    }

    for account in 0..=3u32 {
        for index in [0u32, 1] {
            let (private_key, path) = derive_key(account, 0, index);
            let public_key = Secp256k1
                .to_public(&PrivateKey::from_bytes(&private_key))
                .bytes
                .to_vec();
            out.push(address_vector(
                format!("mnemonic-all-account-{account}-index-{index}"),
                Some(path),
                public_key,
                None,
                true,
            ));
        }
    }

    out
}

/// `sec1_point` says whether `public_key` is a real uncompressed curve point.
/// The node's test vectors are arbitrary 65-byte strings; deriving a
/// "compressed" variant of those would be meaningless.
fn address_vector(
    name: String,
    derivation_path: Option<String>,
    public_key: Vec<u8>,
    expected: Option<String>,
    sec1_point: bool,
) -> AddressVector {
    let uncompressed_address =
        VaultAddress::from_public_key(&PublicKey::from_bytes(&public_key))
            .map(|address| address.to_base58());

    let compressed = sec1_point.then(|| compress_public_key(&public_key));
    let compressed_address = compressed.as_ref().and_then(|compressed| {
        VaultAddress::from_public_key(&PublicKey::from_bytes(compressed))
            .map(|address| address.to_base58())
    });

    let matches = expected
        .as_ref()
        .map(|expected| uncompressed_address.as_deref() == Some(expected.as_str()));

    let note = if !sec1_point {
        "node test vector: address derivation only hashes the 65 bytes, it does not validate the SEC1 prefix"
            .to_string()
    } else if compressed_address.is_some() {
        "compressed key produced an address; this contradicts the pinned node".to_string()
    } else {
        "compressed (33-byte) key has no vault address: AddressTools/validator require 65 bytes".to_string()
    };

    AddressVector {
        name,
        derivation_path,
        public_key_uncompressed_hex: hex::encode(&public_key),
        public_key_compressed_hex: compressed.as_deref().map(hex::encode),
        uncompressed_address,
        compressed_address,
        expected_uncompressed_address: expected,
        matches_node_test_vector: matches,
        note,
    }
}

fn compress_public_key(public_key: &[u8]) -> Vec<u8> {
    // The first byte is 0x04 for an uncompressed key. The remaining 64 bytes
    // are X || Y. We only need the parity of Y to build a 33-byte prefix.
    let mut compressed = Vec::with_capacity(33);
    if public_key.len() == 65 && public_key[0] == 0x04 {
        compressed.push(if public_key[64] & 1 == 0 { 0x02 } else { 0x03 });
        compressed.extend_from_slice(&public_key[1..33]);
    } else {
        // Preserve the input so the node's length check rejects it explicitly.
        compressed.extend_from_slice(public_key);
    }
    compressed
}

fn derive_key(account: u32, change: u32, index: u32) -> ([u8; 32], String) {
    let seed = bip39_seed(TEST_MNEMONIC, "");
    let path_string = format!("m/44'/{ASI_COIN_TYPE}'/{account}'/{change}/{index}");
    let path = DerivationPath::from_str(&path_string).unwrap();
    let xprv = XPrv::derive_from_path(seed, &path).unwrap();
    let bytes: [u8; 32] = xprv.to_bytes();
    (bytes, path_string)
}

/// BIP39 seed: PBKDF2-HMAC-SHA512(mnemonic, "mnemonic" || passphrase), 2048
/// rounds. `bip32` 0.5 only parses 24-word phrases (its `KEY_SIZE` is 32
/// bytes), while Trezor's shared test mnemonic has 12 words, so the seed is
/// derived here and the path is still derived by `bip32`.
fn bip39_seed(mnemonic: &str, passphrase: &str) -> [u8; 64] {
    let salt = format!("mnemonic{passphrase}");
    let mut seed = [0u8; 64];
    pbkdf2::pbkdf2_hmac::<sha2::Sha512>(mnemonic.as_bytes(), salt.as_bytes(), 2048, &mut seed);
    seed
}

fn deploy_vectors() -> Vec<DeployVector> {
    let (private_key, _) = derive_key(0, 0, 0);
    let public_key = Secp256k1
        .to_public(&PrivateKey::from_bytes(&private_key))
        .bytes
        .to_vec();
    let from_address = VaultAddress::from_public_key(&PublicKey::from_bytes(&public_key))
        .unwrap()
        .to_base58();
    // A second mnemonic account is used as the recipient. Its address is
    // derived by the node code, not typed by hand.
    let (recipient_key, _) = derive_key(1, 0, 0);
    let recipient_public = Secp256k1
        .to_public(&PrivateKey::from_bytes(&recipient_key))
        .bytes
        .to_vec();
    let to_address = VaultAddress::from_public_key(&PublicKey::from_bytes(&recipient_public))
        .unwrap()
        .to_base58();

    let mut out = Vec::new();

    let boundaries: [(&str, BigInt); 9] = [
        ("amount-0", BigInt::from(0)),
        ("amount-1", BigInt::from(1)),
        ("amount-2^53-1", (BigInt::from(1) << 53u32) - 1),
        ("amount-2^53", BigInt::from(1) << 53u32),
        ("amount-2^53+1", (BigInt::from(1) << 53u32) + 1),
        ("amount-i64-max-1", BigInt::from(i64::MAX) - 1),
        ("amount-i64-max", BigInt::from(i64::MAX)),
        ("amount-i64-max+1", BigInt::from(i64::MAX) + 1),
        ("amount-2^256-1", TokenAmount::max().to_bigint()),
    ];

    for (name, amount) in boundaries {
        let term = transfer_term(&from_address, &to_address, &amount);
        let note = match name {
            "amount-0" => {
                "deploy passes validate_amounts, but SystemVault.transfer rejects amount 0 at runtime"
            }
            "amount-2^256-1" => "2^256-1 is the largest amount the vault can hold",
            _ => "amount is accepted by validate_amounts and by the static transfer rule",
        };
        out.push(deploy_vector(
            name.to_string(),
            term,
            &private_key,
            TokenAmount::new(BigInt::from(TESTNET_MIN_PHLO_PRICE)).unwrap(),
            TESTNET_MAX_PHLO_LIMIT,
            0,
            Some(note.to_string()),
        ));
    }

    // phlo price / limit edges, including the multiplication overflow edge.
    let phlo_cases: [(&str, BigInt, i64, &str); 6] = [
        (
            "phlo-min-price-max-limit",
            BigInt::from(TESTNET_MIN_PHLO_PRICE),
            TESTNET_MAX_PHLO_LIMIT,
            "testnet minimum price and maximum limit",
        ),
        (
            "phlo-price-zero",
            BigInt::from(0),
            1,
            "zero price is representable and hashes as 32 zero bytes",
        ),
        (
            "phlo-limit-zero",
            BigInt::from(1),
            0,
            "zero limit is accepted by validate_amounts",
        ),
        (
            "phlo-limit-negative",
            BigInt::from(1),
            -1,
            "negative limit must be rejected",
        ),
        (
            "phlo-total-overflow",
            TokenAmount::max().to_bigint(),
            2,
            "price * limit exceeds 2^256-1 and must be rejected",
        ),
        (
            "phlo-price-max-limit-one",
            TokenAmount::max().to_bigint(),
            1,
            "largest representable total charge",
        ),
    ];

    for (name, price, limit, note) in phlo_cases {
        let term = transfer_term(&from_address, &to_address, &BigInt::from(1));
        out.push(DeployVector {
            name: name.to_string(),
            term,
            timestamp: 1_767_225_600_000,
            phlo_price: price.to_string(),
            phlo_limit: limit,
            valid_after_block_number: 0,
            shard_id: TESTNET_SHARD_ID.to_string(),
            expiration_timestamp: None,
            total_phlo_charge: (price.clone() * BigInt::from(limit)).to_string(),
            deploy_amount_validation: Validation::from_data(price, limit),
            serialized_hex: String::new(),
            digest_hex: String::new(),
            public_key_hex: hex::encode(&public_key),
            signature_der_hex: String::new(),
            deploy_id_hex: String::new(),
            term_parses_with_node_parser: false,
            signature_verified_by_node_code: false,
            http_request: serde_json::Value::Null,
            note: note.to_string(),
        });
        // Fill in the serialization fields using the real node code.
        // (Constructed below to keep the declaration readable.)
        let index = out.len() - 1;
        fill_signed_fields(&mut out[index], &private_key, limit);
    }

    // A vector with an expiration timestamp exercises field 13 ordering
    // (fields are encoded in ascending tag order, so 13 comes before 15).
    let term = transfer_term(&from_address, &to_address, &BigInt::from(1));
    out.push(DeployVector {
        name: "expiration-set".to_string(),
        term,
        timestamp: 1_767_225_600_000,
        phlo_price: TESTNET_MIN_PHLO_PRICE.to_string(),
        phlo_limit: TESTNET_MAX_PHLO_LIMIT,
        valid_after_block_number: 49_000,
        shard_id: TESTNET_SHARD_ID.to_string(),
        expiration_timestamp: Some(1_767_225_900_000),
        total_phlo_charge: (BigInt::from(TESTNET_MIN_PHLO_PRICE)
            * BigInt::from(TESTNET_MAX_PHLO_LIMIT))
        .to_string(),
        deploy_amount_validation: Validation::from_data(
            BigInt::from(TESTNET_MIN_PHLO_PRICE),
            TESTNET_MAX_PHLO_LIMIT,
        ),
        serialized_hex: String::new(),
        digest_hex: String::new(),
        public_key_hex: hex::encode(&public_key),
        signature_der_hex: String::new(),
        deploy_id_hex: String::new(),
        term_parses_with_node_parser: false,
        signature_verified_by_node_code: false,
        http_request: serde_json::Value::Null,
        note: "expirationTimestamp is set; field 13 is encoded before field 15".to_string(),
    });
    let index = out.len() - 1;
    fill_signed_fields_with(&mut out[index], &private_key, 49_000, Some(1_767_225_900_000));

    // Encoding edges: omitted field 3, 9-byte varints, field 10 without 13, and
    // a non-default shard string.
    let encoding_cases: [(&str, i64, i64, Option<i64>, &str, &str); 4] = [
        ("timestamp-zero", 0, 0, None, TESTNET_SHARD_ID, "timestamp 0 omits field 3"),
        (
            "int64-max-fields",
            i64::MAX - 1,
            i64::MAX,
            Some(i64::MAX),
            TESTNET_SHARD_ID,
            "timestamp, validAfterBlockNumber and expiration use 9-byte varints",
        ),
        (
            "valid-after-no-expiration",
            1_767_225_600_000,
            49_627,
            None,
            TESTNET_SHARD_ID,
            "field 10 present, field 13 absent",
        ),
        (
            "shard-custom",
            1_767_225_600_000,
            0,
            None,
            "custom-shard",
            "shard string other than root (firmware needs safety checks = prompt)",
        ),
    ];
    for (name, timestamp, valid_after, expiration, shard, note) in encoding_cases {
        out.push(DeployVector {
            name: name.to_string(),
            term: transfer_term(&from_address, &to_address, &BigInt::from(1)),
            timestamp,
            phlo_price: TESTNET_MIN_PHLO_PRICE.to_string(),
            phlo_limit: TESTNET_MAX_PHLO_LIMIT,
            valid_after_block_number: 0,
            shard_id: shard.to_string(),
            expiration_timestamp: None,
            total_phlo_charge: (BigInt::from(TESTNET_MIN_PHLO_PRICE)
                * BigInt::from(TESTNET_MAX_PHLO_LIMIT))
            .to_string(),
            deploy_amount_validation: Validation::from_data(
                BigInt::from(TESTNET_MIN_PHLO_PRICE),
                TESTNET_MAX_PHLO_LIMIT,
            ),
            serialized_hex: String::new(),
            digest_hex: String::new(),
            public_key_hex: hex::encode(&public_key),
            signature_der_hex: String::new(),
            deploy_id_hex: String::new(),
            term_parses_with_node_parser: false,
            signature_verified_by_node_code: false,
            http_request: serde_json::Value::Null,
            note: note.to_string(),
        });
        let index = out.len() - 1;
        fill_signed_fields_with(&mut out[index], &private_key, valid_after, expiration);
    }

    out
}

impl Validation {
    fn from_data(price: BigInt, limit: i64) -> Validation {
        let data = DeployData {
            term: String::new(),
            time_stamp: 0,
            phlo_price: match TokenAmount::new(price) {
                Ok(price) => price,
                Err(error) => {
                    return Validation {
                        accepted: false,
                        reason: Some(error),
                    }
                }
            },
            phlo_limit: limit,
            valid_after_block_number: 0,
            shard_id: TESTNET_SHARD_ID.to_string(),
            expiration_timestamp: None,
            parameters: Vec::new(),
        };
        match data.validate_amounts() {
            Ok(()) => Validation {
                accepted: true,
                reason: None,
            },
            Err(error) => Validation {
                accepted: false,
                reason: Some(error),
            },
        }
    }
}

fn deploy_vector(
    name: String,
    term: String,
    private_key: &[u8; 32],
    price: TokenAmount,
    limit: i64,
    valid_after: i64,
    note: Option<String>,
) -> DeployVector {
    let public_key = Secp256k1
        .to_public(&PrivateKey::from_bytes(private_key))
        .bytes
        .to_vec();
    let mut vector = DeployVector {
        name,
        term,
        timestamp: 1_767_225_600_000,
        phlo_price: price.to_string(),
        phlo_limit: limit,
        valid_after_block_number: valid_after,
        shard_id: TESTNET_SHARD_ID.to_string(),
        expiration_timestamp: None,
        total_phlo_charge: (price.as_bigint() * BigInt::from(limit)).to_string(),
        deploy_amount_validation: Validation::from_data(price.to_bigint(), limit),
        serialized_hex: String::new(),
        digest_hex: String::new(),
        public_key_hex: hex::encode(&public_key),
        signature_der_hex: String::new(),
        deploy_id_hex: String::new(),
        term_parses_with_node_parser: false,
        signature_verified_by_node_code: false,
        http_request: serde_json::Value::Null,
        note: note.unwrap_or_default(),
    };
    fill_signed_fields(&mut vector, private_key, limit);
    vector
}

fn fill_signed_fields(vector: &mut DeployVector, private_key: &[u8; 32], limit: i64) {
    fill_signed_fields_with(
        vector,
        private_key,
        vector.valid_after_block_number,
        vector.expiration_timestamp,
    );
    // Keep limit consistent with the vector's declared value.
    debug_assert_eq!(vector.phlo_limit, limit);
}

fn fill_signed_fields_with(
    vector: &mut DeployVector,
    private_key: &[u8; 32],
    valid_after: i64,
    expiration: Option<i64>,
) {
    let data = DeployData {
        term: vector.term.clone(),
        time_stamp: vector.timestamp,
        phlo_price: TokenAmount::new(BigInt::from_str(&vector.phlo_price).unwrap()).unwrap(),
        phlo_limit: vector.phlo_limit,
        valid_after_block_number: valid_after,
        shard_id: vector.shard_id.clone(),
        expiration_timestamp: expiration,
        parameters: Vec::new(),
    };

    let serialized = data.to_message().encode_to_vec();
    let digest = Blake2b256::hash(serialized.clone());
    let signed = Signed::create(
        data.clone(),
        Box::new(Secp256k1),
        PrivateKey::from_bytes(private_key),
    )
    .expect("signing a well-formed deploy cannot fail");

    let verified = signed.verify();

    vector.valid_after_block_number = valid_after;
    vector.expiration_timestamp = expiration;
    vector.serialized_hex = hex::encode(&serialized);
    vector.digest_hex = hex::encode(&digest);
    vector.signature_der_hex = hex::encode(&signed.sig);
    vector.deploy_id_hex = hex::encode(&signed.sig);
    vector.signature_verified_by_node_code = verified;
    vector.http_request = serde_json::to_value(DeployRequest::from_signed(&signed)).unwrap();
}

fn term_parses(source: &str) -> bool {
    let parser = RholangParser::new();
    matches!(parser.parse(source), validated::Validated::Good(_))
}

/// Checks whether a decimal amount is written as a plain `long_literal` or must
/// use the `bigint_literal` (`n`) suffix. The node's grammar lexes `-?\d+` as a
/// long and `-?\d+n` as a bigint, so a value above i64::MAX needs the suffix.
fn literal_syntax_vectors() -> Vec<LiteralSyntaxVector> {
    let amounts = [
        "0",
        "1",
        "9223372036854775807",
        "9223372036854775808",
        "115792089237316195423570985008687907853269984665640564039457584007913129639935",
    ];

    amounts
        .into_iter()
        .map(|decimal| {
            let plain_parses = term_parses(&format!(r#"@"x"!({decimal})"#));
            let n_suffixed_parses = term_parses(&format!(r#"@"x"!({decimal}n)"#));
            let note = if plain_parses && !n_suffixed_parses {
                "plain literal is a long; the n-suffixed form is not accepted".to_string()
            } else if plain_parses {
                "both forms parse".to_string()
            } else if n_suffixed_parses {
                "only the n-suffixed bigint literal parses".to_string()
            } else {
                "neither form parses".to_string()
            };
            LiteralSyntaxVector {
                decimal: decimal.to_string(),
                plain_parses,
                n_suffixed_parses,
                note,
            }
        })
        .collect()
}

fn amount_policy_vectors() -> Vec<AmountPolicyVector> {
    let cases: [(&str, BigInt, bool, &str); 6] = [
        ("0", BigInt::from(0), false, "Amount must be positive value"),
        ("1", BigInt::from(1), true, "smallest accepted amount"),
        (
            "i64::MAX",
            BigInt::from(i64::MAX),
            true,
            "largest Rholang Int literal",
        ),
        (
            "i64::MAX+1",
            BigInt::from(i64::MAX) + 1,
            true,
            "must use the BigInt n-suffix literal",
        ),
        (
            "2^256-1",
            TokenAmount::max().to_bigint(),
            true,
            "largest value NonNegativeNumber stores",
        ),
        (
            "2^256",
            TokenAmount::max().to_bigint() + 1,
            false,
            "above 2^256-1: deposit cannot store it",
        ),
    ];

    cases
        .into_iter()
        .map(|(label, amount, accepted, note)| {
            let literal = amount_literal(&amount);
            AmountPolicyVector {
                amount: label.to_string(),
                rholang_literal: literal,
                accepted_by_static_vault_policy: accepted,
                reason: if accepted {
                    None
                } else {
                    Some(note.to_string())
                },
                note: note.to_string(),
            }
        })
        .collect()
}

/// Identifier of the transfer template compiled into the firmware. A change to
/// the template text must ship under a new identifier.
const TRANSFER_TEMPLATE_ID: &str = "ASI_TRANSFER_TEMPLATE_V1";

/// Canonical ASI transfer term. `{FROM}`, `{TO}` and `{AMOUNT}` are the only
/// substitutions. Addresses are validated Base58 vault addresses (no quoting
/// needed); `{AMOUNT}` is a decimal Rholang literal with an `n` suffix above
/// i64::MAX. The call sequence matches
/// `asi-chain-wallet-sdk@51ba7e0:src/domains/Deploy/factory/rust.ts:49-86`
/// without the stdout reporting: the target vault is registered explicitly
/// before `transfer`, so the term does not depend on `_transferTemplate`
/// registering it (only true since the pinned node revision).
/// The firmware compiles its own byte-identical copy; the host never supplies
/// the term.
const TRANSFER_TEMPLATE_V1: &str = r#"new
  deployerId(`rho:system:deployerId`),
  rl(`rho:registry:lookup`),
  systemVaultCh,
  vaultCh,
  toVaultCh,
  systemVaultKeyCh,
  resultCh
in {
  rl!(`rho:vault:system`, *systemVaultCh) |
  for (@(_, SystemVault) <- systemVaultCh) {
    @SystemVault!("findOrCreate", "{FROM}", *vaultCh) |
    @SystemVault!("findOrCreate", "{TO}", *toVaultCh) |
    @SystemVault!("deployerAuthKey", *deployerId, *systemVaultKeyCh) |
    for (@(true, vault) <- vaultCh; key <- systemVaultKeyCh; @(true, _) <- toVaultCh) {
      @vault!("transfer", "{TO}", {AMOUNT}, *key, *resultCh)
    }
  }
}"#;

fn amount_literal(amount: &BigInt) -> String {
    if amount > &BigInt::from(i64::MAX) {
        format!("{amount}n")
    } else {
        amount.to_string()
    }
}

fn transfer_term(from_address: &str, to_address: &str, amount: &BigInt) -> String {
    TRANSFER_TEMPLATE_V1
        .replace("{FROM}", from_address)
        .replace("{TO}", to_address)
        .replace("{AMOUNT}", &amount_literal(amount))
}

/// `verify <file>`: reads a JSON array of HTTP deploy bodies (the exact
/// `DeployRequest` the node's `/api/deploy` accepts) and checks each one with
/// the node's own `DeployRequest::to_signed`, which runs `validate_amounts`,
/// parameter validation, algorithm lookup and signature verification.
fn verify_requests(path: &str) -> bool {
    let text = std::fs::read_to_string(path).expect("cannot read verify input");
    let requests: Vec<serde_json::Value> =
        serde_json::from_str(&text).expect("verify input must be a JSON array");
    let mut ok = true;
    for (index, value) in requests.into_iter().enumerate() {
        let label = value
            .get("name")
            .and_then(|v| v.as_str())
            .map(str::to_string)
            .unwrap_or_else(|| format!("#{index}"));
        let expect_valid = value
            .get("expect_valid")
            .and_then(|v| v.as_bool())
            .unwrap_or(true);
        // Optional: the rejection must contain this text, so a case cannot
        // pass by failing for an unrelated reason.
        let expect_error = value
            .get("expect_error")
            .and_then(|v| v.as_str())
            .map(str::to_string);
        let request = match value.get("request") {
            Some(request) => request.clone(),
            None => value.clone(),
        };
        let outcome = match serde_json::from_value::<DeployRequest>(request) {
            Ok(request) => request.to_signed().map(|_| ()).map_err(|e| e.to_string()),
            Err(error) => Err(format!("not a node DeployRequest: {error}")),
        };
        let pass = outcome.is_ok() == expect_valid
            && match (&outcome, &expect_error) {
                (Err(error), Some(expected)) => error.contains(expected.as_str()),
                _ => true,
            };
        ok &= pass;
        println!(
            "{} {label}: {}",
            if pass { "PASS" } else { "FAIL" },
            match &outcome {
                Ok(()) => "accepted by node verification".to_string(),
                Err(error) => format!("rejected: {error}"),
            }
        );
    }
    ok
}
