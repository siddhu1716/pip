//! The laptop's TLS identity. Phones pin the certificate's SHA-256 from the pairing link,
//! so the identity persists, with its private key in Credential Manager or Keychain.
use crate::KeyStore;
use base64::{engine::general_purpose::STANDARD, Engine};
use rcgen::{
    CertificateParams, DistinguishedName, DnType, ExtendedKeyUsagePurpose, IsCa, KeyPair, SanType,
};
use rustls::{
    pki_types::{CertificateDer, PrivateKeyDer, PrivatePkcs8KeyDer},
    ServerConfig,
};
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::{
    net::{IpAddr, Ipv4Addr},
    sync::Arc,
};
use time::{Duration, OffsetDateTime};

const UNAVAILABLE: &str =
    "Pip couldn't create the certificate that phones use to recognise this laptop.";

#[derive(Serialize, Deserialize)]
struct Stored {
    certificate: String,
    key: String,
}

pub struct Identity {
    pub tls: Arc<ServerConfig>,
    pub fingerprint: String,
    /// A new identity can't match any phone's pin.
    pub created: bool,
}

pub fn load(keys: &dyn KeyStore, name: &str, address: IpAddr) -> Result<Identity, String> {
    if let Some(identity) = keys.load()?.as_deref().and_then(restore) {
        return Ok(identity);
    }
    let key = KeyPair::generate().map_err(|_| UNAVAILABLE)?;
    let mut params = CertificateParams::default();
    let mut subject = DistinguishedName::new();
    // A fully qualified hostname can be longer than the X.509 common-name limit.
    let common_name = if !name.is_empty() && name.len() <= 64 {
        name
    } else {
        "Pip Desktop"
    };
    subject.push(DnType::CommonName, common_name);
    params.distinguished_name = subject;
    let localhost = "localhost".try_into().map_err(|_| UNAVAILABLE)?;
    params.subject_alt_names = vec![
        SanType::DnsName(localhost),
        SanType::IpAddress(IpAddr::V4(Ipv4Addr::LOCALHOST)),
    ];
    if !address.is_loopback() {
        params.subject_alt_names.push(SanType::IpAddress(address));
    }
    params.is_ca = IsCa::ExplicitNoCa;
    params.extended_key_usages = vec![ExtendedKeyUsagePurpose::ServerAuth];
    let now = OffsetDateTime::now_utc();
    params.not_before = now - Duration::minutes(5);
    params.not_after = now + Duration::days(3650);
    let certificate = params.self_signed(&key).map_err(|_| UNAVAILABLE)?;
    let stored = serde_json::to_string(&Stored {
        certificate: STANDARD.encode(certificate.der()),
        key: STANDARD.encode(key.serialize_der()),
    })
    .map_err(|_| UNAVAILABLE)?;
    keys.save(&stored)?;
    let mut identity = restore(&stored).ok_or(UNAVAILABLE)?;
    identity.created = true;
    Ok(identity)
}

fn restore(stored: &str) -> Option<Identity> {
    let stored: Stored = serde_json::from_str(stored).ok()?;
    let certificate = STANDARD.decode(stored.certificate).ok()?;
    let key = STANDARD.decode(stored.key).ok()?;
    let fingerprint = format!("{:x}", Sha256::digest(&certificate));
    let tls = ServerConfig::builder_with_provider(Arc::new(crate::provider()))
        .with_safe_default_protocol_versions()
        .ok()?
        .with_no_client_auth()
        .with_single_cert(
            vec![CertificateDer::from(certificate)],
            PrivateKeyDer::Pkcs8(PrivatePkcs8KeyDer::from(key)),
        )
        .ok()?;
    Some(Identity {
        tls: Arc::new(tls),
        fingerprint,
        created: false,
    })
}
