package app.pip.companion;

import android.content.Context;
import android.content.SharedPreferences;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import android.util.Base64;
import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import java.security.Key;
import java.security.KeyStore;
import java.security.MessageDigest;
import java.security.cert.Certificate;
import java.security.cert.CertificateException;
import java.security.cert.X509Certificate;
import java.util.Collections;
import java.util.Set;
import javax.crypto.Cipher;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import javax.crypto.spec.GCMParameterSpec;
import javax.net.ssl.*;

/** HTTPS to the paired laptop, which trusts only the pinned certificate, and the sealed pairing token. */
final class Link {
    private Link() {}

    /** The laptop won't accept this phone's pairing, so sending again can't work until the phone pairs again. */
    static final class PairAgain extends IOException {
        PairAgain(String message) { super(message); }
    }

    static SharedPreferences saved(Context context) { return context.getSharedPreferences("paired-laptop",Context.MODE_PRIVATE); }
    static boolean paired(Context context) { return saved(context).contains("sealed_token"); }
    static String name(Context context) { return saved(context).getString("name","your laptop"); }
    /** The pinned certificate's fingerprint identifies the laptop across new codes and addresses. */
    static String laptop(Context context) { return paired(context) ? saved(context).getString("fingerprint","") : ""; }
    static Set<String> features(Context context) { return saved(context).getStringSet("features",Collections.<String>emptySet()); }
    static boolean offers(Context context, String feature) { return features(context).contains(feature); }

    /** A request to the paired laptop that carries this phone's credential. */
    static HttpsURLConnection open(Context context, String route) throws GeneralSecurityException, IOException {
        SharedPreferences saved=saved(context);
        if(!saved.contains("sealed_token")) throw new PairAgain("Pair Pip with your laptop first.");
        String token;
        try {token=unseal(saved.getString("token_iv",""),saved.getString("sealed_token",""));}
        catch(GeneralSecurityException | IOException | IllegalArgumentException e){throw new PairAgain("This phone can't unlock its pairing. Pair again.");}
        HttpsURLConnection conn=request(saved.getString("url",""),saved.getString("fingerprint",""),route);
        conn.setRequestProperty("Authorization","Bearer "+token);
        conn.setRequestProperty("X-Pip-Device",saved.getString("device",""));
        return conn;
    }

    /** Sends one original file as it was captured. The note travels base64-encoded in a header. */
    static int capture(Context context, File body, String type, String note) throws GeneralSecurityException, IOException {
        HttpsURLConnection conn=open(context,"capture");
        try {
            conn.setRequestProperty("Content-Type",type);
            if(!note.isEmpty()) conn.setRequestProperty("X-Pip-Note",Base64.encodeToString(note.getBytes(StandardCharsets.UTF_8),Base64.NO_WRAP));
            conn.setFixedLengthStreamingMode(body.length());
            try(InputStream input=new FileInputStream(body);OutputStream out=conn.getOutputStream()){
                byte[] buffer=new byte[65536];int n;
                while((n=input.read(buffer))!=-1) out.write(buffer,0,n);
            }
            return conn.getResponseCode();
        } finally {conn.disconnect();}
    }

    /** True when the laptop answered with a certificate other than the paired one. */
    static boolean wrongCertificate(Throwable e) {
        for(int depth=0;e!=null && depth<8;depth++,e=e.getCause()) if(e instanceof CertificateException) return true;
        return false;
    }
    static boolean pinned(Certificate certificate, String fingerprint) {
        try {
            StringBuilder hex=new StringBuilder();
            for(byte b:MessageDigest.getInstance("SHA-256").digest(certificate.getEncoded())) hex.append(Integer.toHexString((b&0xff)|0x100).substring(1));
            return hex.toString().equalsIgnoreCase(fingerprint);
        } catch(GeneralSecurityException e){return false;}
    }
    static HttpsURLConnection request(String base, String fingerprint, String route) throws GeneralSecurityException, IOException {
        X509TrustManager pin=new X509TrustManager(){
            @Override public void checkClientTrusted(X509Certificate[] chain,String auth) throws CertificateException {throw new CertificateException("Pip trusts only its paired laptop.");}
            @Override public void checkServerTrusted(X509Certificate[] chain,String auth) throws CertificateException {
                if(chain==null || chain.length==0 || !pinned(chain[0],fingerprint)) throw new CertificateException("This isn't the paired laptop.");
            }
            @Override public X509Certificate[] getAcceptedIssuers(){return new X509Certificate[0];}
        };
        SSLContext tls=SSLContext.getInstance("TLS");
        tls.init(null,new TrustManager[]{pin},null);
        HttpsURLConnection conn=(HttpsURLConnection)new URL(base+"/v1/"+route).openConnection();
        conn.setSSLSocketFactory(tls.getSocketFactory());
        // The laptop's certificate may not name the address the phone dials. The pin identifies it instead.
        conn.setHostnameVerifier((host,session)->{
            try {Certificate[] peer=session.getPeerCertificates();return peer.length>0 && pinned(peer[0],fingerprint);}
            catch(SSLPeerUnverifiedException e){return false;}
        });
        conn.setInstanceFollowRedirects(false);
        conn.setConnectTimeout(6000); conn.setReadTimeout(150000);
        conn.setRequestMethod("POST"); conn.setDoOutput(true);
        return conn;
    }
    static int exchange(HttpsURLConnection conn, String type, byte[] body) throws IOException {
        conn.setRequestProperty("Content-Type",type);
        conn.setFixedLengthStreamingMode(body.length);
        try(OutputStream out=conn.getOutputStream()){out.write(body);}
        return conn.getResponseCode();
    }
    static String read(HttpsURLConnection conn) throws IOException {
        InputStream stream=conn.getResponseCode()<400?conn.getInputStream():conn.getErrorStream();
        if(stream==null) return "";
        StringBuilder result=new StringBuilder();
        try(BufferedReader reader=new BufferedReader(new InputStreamReader(stream,StandardCharsets.UTF_8))){String line;while((line=reader.readLine())!=null){result.append(line).append("\n");}}
        return result.toString();
    }
    static String problem(Exception e) {
        return e instanceof SSLHandshakeException ? "Pip couldn't verify your laptop. Pair again with a new code." : e.getMessage();
    }
    private static SecretKey pairingKey() throws GeneralSecurityException, IOException {
        KeyStore keys=KeyStore.getInstance("AndroidKeyStore");
        keys.load(null);
        Key key=keys.getKey("pip-pairing",null);
        if(key instanceof SecretKey) return (SecretKey)key;
        KeyGenerator generator=KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES,"AndroidKeyStore");
        generator.init(new KeyGenParameterSpec.Builder("pip-pairing",KeyProperties.PURPOSE_ENCRYPT | KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE).setKeySize(256).build());
        return generator.generateKey();
    }
    static String[] seal(String token) throws GeneralSecurityException, IOException {
        Cipher cipher=Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(Cipher.ENCRYPT_MODE,pairingKey());
        byte[] sealed=cipher.doFinal(token.getBytes(StandardCharsets.UTF_8));
        return new String[]{Base64.encodeToString(cipher.getIV(),Base64.NO_WRAP),Base64.encodeToString(sealed,Base64.NO_WRAP)};
    }
    static String unseal(String iv, String sealed) throws GeneralSecurityException, IOException {
        Cipher cipher=Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(Cipher.DECRYPT_MODE,pairingKey(),new GCMParameterSpec(128,Base64.decode(iv,Base64.NO_WRAP)));
        return new String(cipher.doFinal(Base64.decode(sealed,Base64.NO_WRAP)),StandardCharsets.UTF_8);
    }
    static String laptopAddress(String value) {
        if(value==null) return null;
        try {
            URI target=new URI(value);
            String host=target.getHost(), path=target.getRawPath();
            boolean valid="https".equals(target.getScheme()) && host!=null && host.matches("(10\\.|192\\.168\\.|172\\.(1[6-9]|2[0-9]|3[01])\\.)[0-9.]+")
                && target.getPort()>0 && target.getPort()<65536 && target.getRawUserInfo()==null
                && (path==null || path.isEmpty() || path.equals("/")) && target.getRawQuery()==null && target.getRawFragment()==null;
            return valid?"https://"+host+":"+target.getPort():null;
        } catch(URISyntaxException e){return null;}
    }
}
