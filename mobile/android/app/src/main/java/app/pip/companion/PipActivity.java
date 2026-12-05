package app.pip.companion;

import android.app.Activity;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.res.ColorStateList;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.RippleDrawable;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import android.util.Base64;
import android.view.Gravity;
import android.view.WindowInsets;
import android.net.Uri;
import android.os.Bundle;
import android.view.View;
import android.widget.*;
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
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.*;
import javax.crypto.Cipher;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import javax.crypto.spec.GCMParameterSpec;
import javax.net.ssl.*;
import org.json.JSONArray;
import org.json.JSONObject;

public final class PipActivity extends Activity {
    private static final String HOW_TO_PAIR = "On your laptop open Pip Desk → Phone inbox → Pair a phone, then scan the code.";
    private static final String OLD_LINK = "This pairing link is from an older Pip. On your laptop, open Pip Desk, choose Phone inbox, then Pair a phone, and scan the new code.";
    private static final String[] MEDIA = {"image/png","image/jpeg","video/mp4","video/quicktime"};
    private final ExecutorService worker = Executors.newSingleThreadExecutor();
    private EditText pairing, message;
    private TextView reply, attachment, unavailable;
    private LinearLayout layout, home, capture, focusCard;
    private TextView overview, heroTitle, heroSubtitle;
    private final Button[] tabs = new Button[2];
    private Button refreshButton, chooseButton, saveButton, askButton, findButton;
    private Uri media;
    private String mime;
    private boolean busy;

    private int dp(int n) { return (int)(n * getResources().getDisplayMetrics().density + .5f); }
    private GradientDrawable surface(int color, int radius, boolean border) {
        GradientDrawable shape = new GradientDrawable();
        shape.setColor(getColor(color));
        shape.setCornerRadius(dp(radius));
        if (border) shape.setStroke(dp(1), getColor(R.color.pip_line));
        return shape;
    }
    private LinearLayout.LayoutParams spaced(int gap) {
        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(-1, -2);
        params.topMargin = dp(gap);
        return params;
    }
    private LinearLayout column() {
        LinearLayout box = new LinearLayout(this);
        box.setOrientation(LinearLayout.VERTICAL);
        return box;
    }
    private TextView text(String value, int size, int color) {
        TextView view = new TextView(this);
        view.setTextSize(size);
        view.setTextColor(getColor(color));
        view.setText(value);
        return view;
    }
    private TextView label(String value, int size) {
        TextView view = text(value, size, R.color.pip_ink);
        if (size >= 21) view.setTypeface(Typeface.SERIF, Typeface.BOLD);
        layout.addView(view, spaced(6));
        return view;
    }
    private EditText field(String label, String hint) {
        TextView name = label(label, 15);
        name.setTypeface(Typeface.DEFAULT, Typeface.BOLD);
        EditText view = new EditText(this);
        view.setId(View.generateViewId());
        name.setLabelFor(view.getId());
        view.setHint(hint);
        view.setTextColor(getColor(R.color.pip_ink));
        view.setHintTextColor(getColor(R.color.pip_muted));
        view.setBackground(surface(R.color.pip_paper, 12, true));
        view.setPadding(dp(14),dp(10),dp(14),dp(10));
        view.setMinHeight(dp(52));
        layout.addView(view,spaced(6));
        return view;
    }
    private void styleButton(Button button, boolean primary, boolean selected) {
        int fill = primary ? R.color.pip_pine : selected ? R.color.pip_pear : R.color.pip_paper;
        button.setBackground(new RippleDrawable(ColorStateList.valueOf(0x304f815c),surface(fill,22,!primary && !selected),null));
        button.setTextColor(new ColorStateList(new int[][]{{-android.R.attr.state_enabled},{}},
            new int[]{getColor(R.color.pip_muted),getColor(primary ? R.color.pip_on_pine : selected ? R.color.pip_pine : R.color.pip_ink)}));
        button.setStateListAnimator(null);
        button.setMinHeight(dp(48)); button.setMinimumHeight(dp(48));
        button.setTextSize(15); button.setAllCaps(false);
        button.setTypeface(Typeface.create("sans-serif-medium",Typeface.NORMAL));
        button.setPadding(dp(12),dp(6),dp(12),dp(6));
    }
    private Button button(String title, boolean primary, View.OnClickListener action) {
        Button button = new Button(this);
        styleButton(button, primary, false);
        button.setText(title); button.setOnClickListener(action);
        layout.addView(button,spaced(8)); return button;
    }
    private Button button(String title, View.OnClickListener action) { return button(title,false,action); }
    private LinearLayout card(LinearLayout page) {
        LinearLayout box=column();
        box.setBackground(surface(R.color.pip_card,18,true));
        box.setPadding(dp(18),dp(12),dp(18),dp(18));
        page.addView(box,spaced(14));
        return box;
    }
    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        ScrollView scroll = new ScrollView(this);
        scroll.setBackgroundColor(getColor(R.color.pip_paper));
        if (android.os.Build.VERSION.SDK_INT >= 30) {
            getWindow().setDecorFitsSystemWindows(false);
            scroll.setOnApplyWindowInsetsListener((view,insets)->{
                android.graphics.Insets bars=insets.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout() | WindowInsets.Type.ime());
                view.setPadding(bars.left,bars.top,bars.right,bars.bottom);
                return insets;
            });
        }
        boolean dark=(getResources().getConfiguration().uiMode & android.content.res.Configuration.UI_MODE_NIGHT_MASK)==android.content.res.Configuration.UI_MODE_NIGHT_YES;
        getWindow().getDecorView().setSystemUiVisibility(dark ? 0 : View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR | View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR);
        getWindow().setStatusBarColor(getColor(R.color.pip_paper));
        getWindow().setNavigationBarColor(getColor(R.color.pip_paper));
        LinearLayout page=column();
        int gutter=dp(getResources().getConfiguration().screenWidthDp>=600 ? 32 : 16);
        page.setPadding(gutter,dp(12),gutter,dp(28));
        scroll.addView(page); setContentView(scroll);
        TextView brand=text("Pip",29,R.color.pip_ink);
        brand.setTypeface(Typeface.SERIF,Typeface.BOLD); page.addView(brand);
        LinearLayout hero=new LinearLayout(this);
        hero.setGravity(Gravity.CENTER_VERTICAL);
        hero.setPadding(dp(20),dp(20),dp(12),dp(20));
        hero.setBackground(surface(R.color.pip_pine,22,false));
        page.addView(hero,spaced(10));
        LinearLayout copy=column();
        hero.addView(copy,new LinearLayout.LayoutParams(0,-2,1));
        heroTitle=text("My Pip",36,R.color.pip_on_pine);
        heroTitle.setTypeface(Typeface.SERIF,Typeface.NORMAL); copy.addView(heroTitle);
        heroSubtitle=text("",16,R.color.pip_pear); copy.addView(heroSubtitle,spaced(5));
        ImageView portrait=new ImageView(this);
        portrait.setImageResource(R.drawable.pip_sprout);
        portrait.setScaleType(ImageView.ScaleType.FIT_CENTER);
        portrait.setBackground(surface(R.color.pip_pear,80,false));
        portrait.setPadding(dp(5),dp(5),dp(5),dp(5));
        portrait.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
        hero.addView(portrait,new LinearLayout.LayoutParams(dp(88),dp(88)));
        LinearLayout nav=new LinearLayout(this); page.addView(nav,spaced(12));
        String[] titles={"My Pip","Capture & chat"};
        for(int i=0;i<titles.length;i++){
            final boolean show=i==0;
            Button tab=new Button(this); tabs[i]=tab; tab.setText(titles[i]);
            tab.setOnClickListener(v->showHome(show));
            LinearLayout.LayoutParams params=new LinearLayout.LayoutParams(0,-2,1);
            if(i>0)params.leftMargin=dp(8);
            nav.addView(tab,params);
        }
        home=column();page.addView(home);
        capture=column();page.addView(capture);
        layout=card(home);
        label("Pair your laptop",22);
        overview=label("",16);
        pairing=field("Pairing link","Paste the pip://pair link");
        pairing.setSingleLine(); pairing.setInputType(0x81);
        pairing.setTypeface(Typeface.DEFAULT);
        button("Pair",true,v -> pair(pairing.getText().toString()));
        label(HOW_TO_PAIR+" You can also paste its link here.",15);
        refreshButton=button("Refresh status",v -> send("overview",""));
        layout=card(capture);
        label("Send to Pip",22);
        message=field("Message or link","Add a note, paste a link or ask a question"); message.setMinLines(2);
        attachment=label("",16);
        chooseButton=button("Choose a photo or video",v -> { Intent i=new Intent(Intent.ACTION_OPEN_DOCUMENT); i.setType("*/*"); i.putExtra(Intent.EXTRA_MIME_TYPES,MEDIA); i.addCategory(Intent.CATEGORY_OPENABLE); startActivityForResult(i,1); });
        saveButton=button("Save to Pip",true,v -> send("capture"));
        askButton=button("Ask my laptop",v -> send("ask"));
        findButton=button("Find a save",v -> send("search"));
        unavailable=label("",15);
        focusCard=layout=card(capture);
        label("Focus",22);
        button("Start desk focus",v -> send("focus:on"));
        button("Finish desk focus",v -> send("focus:off"));
        layout=page;
        reply=label("",18); reply.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        showPairing();
        Intent in=getIntent();
        boolean sharing=Intent.ACTION_SEND.equals(in.getAction());
        showHome(!sharing);
        // Recreating this screen, or reopening it from Recents, delivers the used pairing link again.
        if(state==null && Intent.ACTION_VIEW.equals(in.getAction()) && in.getData()!=null && (in.getFlags() & Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY)==0){
            pairing.setText(in.getDataString());
            // A link opened from a web page or message must not silently replace a working pairing.
            if(paired().contains("sealed_token")) reportResult("This phone is already paired with "+paired().getString("name","your laptop")+". Tap Pair to replace that pairing.");
            else pair(in.getDataString());
        }
        else if(!sharing) refresh();
        if(sharing){
            CharSequence text=in.getCharSequenceExtra(Intent.EXTRA_TEXT); if(text!=null) message.setText(text);
            Uri shared=in.getParcelableExtra(Intent.EXTRA_STREAM); if(shared!=null) attach(shared,in.getType());
        }
    }
    private void showHome(boolean show) {
        heroTitle.setText(show ? "My Pip" : "Capture & chat");
        heroSubtitle.setText(show ? "Your companion on this phone." : "Save something to your laptop.");
        for(int i=0;i<tabs.length;i++){
            boolean selected=show==(i==0);
            tabs[i].setSelected(selected);
            styleButton(tabs[i],false,selected);
        }
        home.setVisibility(show?View.VISIBLE:View.GONE);
        capture.setVisibility(show?View.GONE:View.VISIBLE);
    }
    private void reportResult(String text) {
        reply.setText(text);
        if (android.text.TextUtils.isEmpty(text) || "Contacting Pip…".equals(text)) return;
        reply.post(() -> {
            if (!isDestroyed()) reply.requestRectangleOnScreen(
                new android.graphics.Rect(0, 0, reply.getWidth(), reply.getLineHeight()), true);
        });
    }
    private SharedPreferences paired() { return getSharedPreferences("paired-laptop",MODE_PRIVATE); }
    private void showPairing() {
        SharedPreferences saved=paired();
        boolean linked=saved.contains("sealed_token");
        overview.setText(linked ? "Paired with "+saved.getString("name","your laptop")+"." : getPreferences(0).contains("link") ? OLD_LINK : "Not paired yet.");
        Set<String> features=saved.getStringSet("features",Collections.<String>emptySet());
        String[] offers={"capture","search","ask","focus"}, uses={"saving","finding saves","asking questions","desk focus"};
        View[][] controls={{chooseButton,saveButton},{findButton},{askButton},{focusCard}};
        List<String> missing=new ArrayList<>();
        for(int i=0;i<offers.length;i++){
            boolean offered=!linked || features.contains(offers[i]);
            if(!offered) missing.add(uses[i]);
            for(View control:controls[i]) control.setVisibility(offered?View.VISIBLE:View.GONE);
        }
        refreshButton.setVisibility(features.contains("state")?View.VISIBLE:View.GONE);
        unavailable.setText(missing.isEmpty()?"":"Your laptop doesn't offer "+android.text.TextUtils.join(" or ",missing)+" yet.");
        unavailable.setVisibility(missing.isEmpty()?View.GONE:View.VISIBLE);
    }
    private void refresh() {
        if(paired().getStringSet("features",Collections.<String>emptySet()).contains("state")) send("overview","");
    }
    private static String summary(JSONObject info, String name) {
        String mood=info.optString("mood"), project=info.optString("project"), next=info.optString("next");
        return "Paired with "+name+(mood.isEmpty()?"":" · "+mood)+"\n"+(info.has("saved")?info.optInt("saved")+" saved items · ":"")+
                "Focus "+(info.optBoolean("focus")?"on":"off")+(project.isEmpty()?"":"\nProject: "+project)+(next.isEmpty()?"":"\nNext: "+next);
    }
    private void attach(Uri uri, String type) {
        if(!"content".equals(uri.getScheme())) {reportResult("Choose a shared media file.");return;}
        media=uri; mime=type; attachment.setText("Attached  ·  "+type);
    }
    @Override protected void onActivityResult(int request,int result,Intent data) {
        super.onActivityResult(request,result,data);
        if(request==1 && result==RESULT_OK && data!=null && data.getData()!=null) attach(data.getData(),getContentResolver().getType(data.getData()));
    }
    private static boolean pinned(Certificate certificate, String fingerprint) {
        try {
            StringBuilder hex=new StringBuilder();
            for(byte b:MessageDigest.getInstance("SHA-256").digest(certificate.getEncoded())) hex.append(Integer.toHexString((b&0xff)|0x100).substring(1));
            return hex.toString().equalsIgnoreCase(fingerprint);
        } catch(GeneralSecurityException e){return false;}
    }
    private static HttpsURLConnection request(String base, String fingerprint, String route) throws GeneralSecurityException, IOException {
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
    private static int exchange(HttpsURLConnection conn, String type, byte[] body) throws IOException {
        conn.setRequestProperty("Content-Type",type);
        conn.setFixedLengthStreamingMode(body.length);
        try(OutputStream out=conn.getOutputStream()){out.write(body);}
        return conn.getResponseCode();
    }
    private static String read(HttpsURLConnection conn) throws IOException {
        InputStream stream=conn.getResponseCode()<400?conn.getInputStream():conn.getErrorStream();
        if(stream==null) return "";
        StringBuilder result=new StringBuilder();
        try(BufferedReader reader=new BufferedReader(new InputStreamReader(stream,StandardCharsets.UTF_8))){String line;while((line=reader.readLine())!=null){result.append(line).append("\n");}}
        return result.toString();
    }
    private static String problem(Exception e) {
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
    private static String[] seal(String token) throws GeneralSecurityException, IOException {
        Cipher cipher=Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(Cipher.ENCRYPT_MODE,pairingKey());
        byte[] sealed=cipher.doFinal(token.getBytes(StandardCharsets.UTF_8));
        return new String[]{Base64.encodeToString(cipher.getIV(),Base64.NO_WRAP),Base64.encodeToString(sealed,Base64.NO_WRAP)};
    }
    private static String unseal(String iv, String sealed) throws GeneralSecurityException, IOException {
        Cipher cipher=Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(Cipher.DECRYPT_MODE,pairingKey(),new GCMParameterSpec(128,Base64.decode(iv,Base64.NO_WRAP)));
        return new String(cipher.doFinal(Base64.decode(sealed,Base64.NO_WRAP)),StandardCharsets.UTF_8);
    }
    private static String laptopAddress(String value) {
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
    private void pair(String text) {
        if(busy) return;
        Uri link=Uri.parse(text.trim());
        if("http".equals(link.getScheme())) {reportResult(OLD_LINK);return;}
        boolean pip="pip".equals(link.getScheme()) && "pair".equals(link.getHost());
        String base=pip?laptopAddress(link.getQueryParameter("u")):null, code=pip?link.getQueryParameter("c"):null,
            pin=pip?link.getQueryParameter("f"):null, named=pip?link.getQueryParameter("n"):null;
        if(base==null || code==null || !code.matches("[A-Za-z0-9_-]{16,64}") || pin==null || !pin.matches("[0-9A-Fa-f]{64}")) {
            reportResult("This isn't a complete Pip pairing link. "+HOW_TO_PAIR);return;
        }
        String fingerprint=pin.toLowerCase(Locale.ROOT), name=named==null || named.trim().isEmpty() ? "your laptop" : named.trim();
        busy=true; reportResult("Contacting Pip…");
        worker.execute(() -> {
            HttpsURLConnection conn=null;
            try {
                conn=request(base,fingerprint,"pair");
                int status=exchange(conn,"application/json",new JSONObject().put("code",code).toString().getBytes(StandardCharsets.UTF_8));
                String body=read(conn);
                if(status==401) throw new IOException("This code expired or was already used. Show a new code on your laptop.");
                if(status==409) throw new IOException(new JSONObject(body).optString("error","Your laptop refused this phone."));
                if(status==400) throw new IOException("Your laptop couldn't read this code. Show a new code on your laptop.");
                if(status!=201) throw new IOException("Laptop returned HTTP "+status+". Check pairing and the local AI.");
                JSONObject device=new JSONObject(body);
                if(!"phone".equals(device.optString("role"))) throw new IOException("This code isn't for a phone. Show a phone pairing code on your laptop.");
                Set<String> features=new HashSet<>();
                JSONArray offered=device.getJSONArray("features");
                for(int i=0;i<offered.length();i++) features.add(offered.getString(i));
                String[] sealed=seal(device.getString("token"));
                if(!paired().edit().clear().putString("url",base).putString("fingerprint",fingerprint).putString("device",device.getString("id"))
                        .putString("token_iv",sealed[0]).putString("sealed_token",sealed[1]).putString("name",name).putStringSet("features",features).commit())
                    throw new IOException("This phone couldn't save the pairing. Pair again.");
                getPreferences(0).edit().remove("link").apply();
                runOnUiThread(()->{
                    pairing.setText(""); showPairing(); reportResult("Paired with "+name+".");
                    overview.post(()->{if(!isDestroyed())refresh();});
                });
            } catch(Exception e){runOnUiThread(()->reportResult(problem(e)));}
            finally {if(conn!=null)conn.disconnect();runOnUiThread(()->busy=false);}
        });
    }
    private void send(String action) { send(action,message.getText().toString().trim()); }
    private void send(String action, String text) {
        if(busy) return;
        SharedPreferences saved=paired();
        if(!saved.contains("sealed_token")) {reportResult("Pair your laptop first. "+HOW_TO_PAIR);return;}
        Uri file=action.equals("capture") ? media:null;
        String type=file==null?"text/plain":mime;
        if(file==null && text.isEmpty() && !action.startsWith("focus") && !action.equals("overview")) {reportResult("Enter some text first.");return;}
        if(file!=null && !Arrays.asList(MEDIA).contains(type)){reportResult("Choose a PNG, JPEG, MP4 or MOV.");return;}
        String route=action.equals("overview")?"state":action.startsWith("focus")?"focus":action;
        String base=saved.getString("url",""), fingerprint=saved.getString("fingerprint",""), device=saved.getString("device",""),
            iv=saved.getString("token_iv",""), sealed=saved.getString("sealed_token",""), name=saved.getString("name","your laptop");
        busy=true; reportResult("Contacting Pip…");
        worker.execute(() -> {
            HttpsURLConnection conn=null;
            try {
                String token;
                try {token=unseal(iv,sealed);}
                catch(GeneralSecurityException | IOException | IllegalArgumentException e){throw new IOException("This phone can't unlock its pairing. Pair again.");}
                conn=request(base,fingerprint,route);
                conn.setRequestProperty("Authorization","Bearer "+token);
                conn.setRequestProperty("X-Pip-Device",device);
                int status;
                if(file!=null) {
                    conn.setRequestProperty("Content-Type",type);
                    conn.setRequestProperty("X-Pip-Note",Base64.encodeToString(text.getBytes(StandardCharsets.UTF_8),Base64.NO_WRAP));
                    long limit=(type.startsWith("video/")?64L:16L)*1024*1024;
                    File staging=File.createTempFile("pip-share-", ".media",getCacheDir());
                    try {
                        try(InputStream input=getContentResolver().openInputStream(file); OutputStream out=new FileOutputStream(staging)){
                            if(input==null) throw new IOException("The shared file is unavailable.");
                            byte[] buf=new byte[32768]; int n; long total=0;
                            while((n=input.read(buf))!=-1){
                                total+=n;
                                if(total>limit) throw new IOException("The file exceeds the laptop upload limit.");
                                out.write(buf,0,n);
                            }
                        }
                        conn.setFixedLengthStreamingMode(staging.length());
                        try(InputStream input=new FileInputStream(staging);OutputStream out=conn.getOutputStream()){
                            byte[] buf=new byte[32768];int n;while((n=input.read(buf))!=-1)out.write(buf,0,n);
                        }
                    } finally {staging.delete();}
                    status=conn.getResponseCode();
                }
                else if(route.equals("capture")) status=exchange(conn,"text/plain",text.getBytes(StandardCharsets.UTF_8));
                else {
                    JSONObject body=new JSONObject();
                    if(route.equals("focus")) body.put("request_id",UUID.randomUUID().toString()).put("active",action.equals("focus:on"));
                    else if(!route.equals("state")) body.put("query",text);
                    status=exchange(conn,"application/json",body.toString().getBytes(StandardCharsets.UTF_8));
                }
                String result=read(conn);
                if(status==401){paired().edit().clear().apply();throw new IOException("Your laptop removed this phone. Pair again.");}
                if(status==404) throw new IOException("Your laptop doesn't offer that yet.");
                if(route.equals("capture") && (status==400 || status==411 || status==413 || status==415))
                    throw new IOException("Your laptop couldn't save this. Share a PNG or JPEG photo, an MP4 or MOV video, or a link.");
                if(status<200 || status>=300) throw new IOException("Laptop returned HTTP "+status+". Check pairing and the local AI.");
                String shown=route.equals("capture")?"Saved on your laptop.":route.equals("focus")?"Desk focus requested.":
                        route.equals("state")?summary(new JSONObject(result),name):new JSONObject(result).getString("result");
                runOnUiThread(()->{
                    if(route.equals("state")){overview.setText(shown);reportResult("");}
                    else reportResult(shown);
                    if(route.equals("capture")){media=null;attachment.setText("");message.setText("");}
                    if(route.equals("focus")) overview.postDelayed(()->{if(!isDestroyed())refresh();},350);
                });
            } catch(Exception e){runOnUiThread(()->{
                if(route.equals("state")) overview.setText("Laptop unavailable. Check pairing and Wi-Fi.");
                if(!paired().contains("sealed_token")) showPairing();
                reportResult(problem(e));
            });}
            finally {if(conn!=null)conn.disconnect();runOnUiThread(()->busy=false);}
        });
    }
    @Override protected void onDestroy(){worker.shutdown();super.onDestroy();}
}
