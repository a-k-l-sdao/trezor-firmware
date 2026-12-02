//! ASI fork: runtime check of the firmware transfer template against the
//! pinned node.
//!
//! This file is NOT part of f1r3node-rust. `asi/scripts/node-template-check.sh`
//! copies it into a throwaway worktree of the pinned node revision as
//! `casper/tests/util/rholang/asi_transfer_template_test.rs` and runs it with
//! the node's own test harness (genesis, block creation, runtime manager).
//!
//! The template text is read from `common/tests/fixtures/asi/vectors.json`
//! (path in `ASI_VECTORS`), which is the same text the firmware compiles.

use casper::rust::util::{construct_deploy, proto_util};
use crypto::rust::signatures::secp256k1::Secp256k1;
use crypto::rust::signatures::signatures_alg::SignaturesAlg;
use models::rhoapi::expr::ExprInstance;
use models::rhoapi::Par;
use num_bigint::BigInt;
use rholang::rust::interpreter::util::vault_address::VaultAddress;

use crate::helper::test_node::TestNode;
use crate::util::genesis_builder::GenesisBuilder;

struct Template {
    id: String,
    text: String,
    recipient: String,
}

fn load_template() -> Template {
    let path = std::env::var("ASI_VECTORS").expect("ASI_VECTORS must point at vectors.json");
    let json: serde_json::Value =
        serde_json::from_str(&std::fs::read_to_string(path).unwrap()).unwrap();
    let recipient = json["addresses"]
        .as_array()
        .unwrap()
        .iter()
        .find(|a| a["name"] == "mnemonic-all-account-1-index-0")
        .unwrap()["uncompressed_address"]
        .as_str()
        .unwrap()
        .to_string();
    Template {
        id: json["transfer_template"]["id"].as_str().unwrap().to_string(),
        text: json["transfer_template"]["text"].as_str().unwrap().to_string(),
        recipient,
    }
}

fn render(template: &Template, from: &str, to: &str, amount: &BigInt) -> String {
    let literal = if amount > &BigInt::from(i64::MAX) {
        format!("{amount}n")
    } else {
        amount.to_string()
    };
    template
        .text
        .replace("{FROM}", from)
        .replace("{TO}", to)
        .replace("{AMOUNT}", &literal)
}

fn balance_term(address: &str) -> String {
    format!(
        r#"new return, rl(`rho:registry:lookup`), svCh, vaultCh, balCh in {{
  rl!(`rho:vault:system`, *svCh) |
  for (@(_, SystemVault) <- svCh) {{
    @SystemVault!("findOrCreate", "{address}", *vaultCh) |
    for (@(true, vault) <- vaultCh) {{
      @vault!("balance", *balCh) |
      for (@balance <- balCh) {{ return!(balance) }}
    }}
  }}
}}"#
    )
}

fn as_bigint(par: &Par) -> BigInt {
    match par.exprs.first().and_then(|e| e.expr_instance.as_ref()) {
        Some(ExprInstance::GBigInt(bytes)) => BigInt::from_signed_bytes_be(bytes),
        Some(ExprInstance::GInt(value)) => BigInt::from(*value),
        other => panic!("expected an integer balance, got {other:?}"),
    }
}

async fn balance(node: &TestNode, state: &prost::bytes::Bytes, address: &str) -> BigInt {
    let deploy = construct_deploy::source_deploy_now_full(
        balance_term(address),
        Some(1_000_000),
        None,
        Some(construct_deploy::DEFAULT_SEC2.clone()),
        None,
        Some(node.genesis.shard_id.clone()),
    )
    .unwrap();
    let results = node
        .runtime_manager
        .capture_results(state, &deploy)
        .await
        .unwrap();
    assert_eq!(results.len(), 1, "balance query returned {results:?}");
    as_bigint(&results[0])
}

/// Sends one template transfer in its own block and returns
/// (deploy errored, sender delta, recipient delta, phlo cost).
async fn transfer_in_block(
    node: &mut TestNode,
    state: &mut prost::bytes::Bytes,
    template: &Template,
    from: &str,
    to: &str,
    amount: &BigInt,
) -> (bool, BigInt, BigInt, u64) {
    let before_from = balance(node, state, from).await;
    let before_to = balance(node, state, to).await;

    let term = render(template, from, to, amount);
    let deploy = construct_deploy::source_deploy_now_full(
        term,
        Some(1_000_000),
        None,
        None, // DEFAULT_SEC: a genesis-funded vault
        None,
        Some(node.genesis.shard_id.clone()),
    )
    .unwrap();
    let block = node.add_block_from_deploys(&[deploy]).await.unwrap();
    let processed = &block.body.deploys[0];
    *state = proto_util::post_state_hash(&block);

    let after_from = balance(node, state, from).await;
    let after_to = balance(node, state, to).await;
    (
        processed.is_failed,
        after_from - before_from,
        after_to - before_to,
        processed.cost.cost,
    )
}

#[tokio::test(flavor = "multi_thread", worker_threads = 4)]
async fn asi_transfer_template_executes_on_the_pinned_node() {
    let template = load_template();
    assert_eq!(template.id, "ASI_TRANSFER_TEMPLATE_V1");

    let genesis = GenesisBuilder::new()
        .build_genesis_with_parameters(None)
        .await
        .unwrap();
    let mut node = TestNode::standalone(genesis).await.unwrap();
    let mut state = proto_util::post_state_hash(&node.genesis);

    let from = VaultAddress::from_public_key(&Secp256k1.to_public(&construct_deploy::DEFAULT_SEC))
        .unwrap()
        .to_base58();
    let to = template.recipient.clone();

    // 1 base unit to a fresh (unregistered) vault.
    let (errored, d_from, d_to, cost) =
        transfer_in_block(&mut node, &mut state, &template, &from, &to, &BigInt::from(1)).await;
    println!("ASI amount=1 errored={errored} d_from={d_from} d_to={d_to} cost={cost}");
    assert!(!errored);
    assert_eq!(d_to, BigInt::from(1));
    assert_eq!(d_from, -(BigInt::from(1) + BigInt::from(cost)));

    // A second transfer to the now-registered vault.
    let (errored, _, d_to, _) =
        transfer_in_block(&mut node, &mut state, &template, &from, &to, &BigInt::from(7)).await;
    assert!(!errored);
    assert_eq!(d_to, BigInt::from(7));

    // i64::MAX + 1 needs the BigInt literal; it parses and runs, and the vault
    // refuses it for insufficient funds without moving anything.
    let big = BigInt::from(i64::MAX) + 1;
    let (errored, d_from, d_to, cost) =
        transfer_in_block(&mut node, &mut state, &template, &from, &to, &big).await;
    println!("ASI amount=i64::MAX+1 errored={errored} d_from={d_from} d_to={d_to} cost={cost}");
    assert!(!errored);
    assert_eq!(d_to, BigInt::from(0));
    assert_eq!(d_from, -BigInt::from(cost));

    // Amount 0 is refused by the vault ("Amount must be positive value").
    let (errored, d_from, d_to, cost) =
        transfer_in_block(&mut node, &mut state, &template, &from, &to, &BigInt::from(0)).await;
    println!("ASI amount=0 errored={errored} d_from={d_from} d_to={d_to} cost={cost}");
    assert_eq!(d_to, BigInt::from(0));
    assert_eq!(d_from, -BigInt::from(cost));
}
