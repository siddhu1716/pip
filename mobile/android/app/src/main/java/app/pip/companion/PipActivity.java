package app.pip.companion;

import android.app.Activity;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import android.view.View;
import android.widget.*;
import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.*;

public final class PipActivity extends Activity {
    private final ExecutorService worker = Executors.newSingleThreadExecutor();
    private EditText pairing, message;
    private TextView reply, attachment;
    private LinearLayout layout, home, capture;
    private TextView overview;
    private Button dockButton, waveButton;
    private boolean docked;
    private Uri media;
    private String mime;
    private boolean busy;

    private int dp(int n) { return (int)(n * getResources().getDisplayMetrics().density + .5f); }
    private TextView label(String text, int size) {
        TextView view = new TextView(this);
        view.setTextSize(size); view.setTextColor(0xff172139); view.setText(text);
        layout.addView(view); return view;
    }
    private EditText field(String hint) {
        EditText view = new EditText(this);
        view.setHint(hint); view.setMinHeight(dp(52)); layout.addView(view); return view;
    }
    private Button button(String title, View.OnClickListener action) {
        Button button = new Button(this);
        button.setText(title); button.setAllCaps(false); button.setOnClickListener(action); layout.addView(button); return button;
    }
    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        ScrollView scroll = new ScrollView(this);
        layout = new LinearLayout(this); layout.setOrientation(LinearLayout.VERTICAL);
        layout.setPadding(dp(22), dp(48), dp(22), dp(42)); layout.setBackgroundColor(0xfff0f3ff);
        scroll.addView(layout); setContentView(scroll);
        LinearLayout page=layout;
        LinearLayout nav=new LinearLayout(this);
        page.addView(nav);
        for(String title:new String[]{"My Pip","Capture & chat"}){
            Button tab=new Button(this);tab.setAllCaps(false);tab.setText(title);
            tab.setOnClickListener(v->showHome(title.equals("My Pip")));
            nav.addView(tab,new LinearLayout.LayoutParams(0,-2,1));
        }
        home=new LinearLayout(this);home.setOrientation(LinearLayout.VERTICAL);page.addView(home);
        capture=new LinearLayout(this);capture.setOrientation(LinearLayout.VERTICAL);page.addView(capture);
        layout=home;
        ImageView portrait=new ImageView(this);
        portrait.setImageResource(getResources().getIdentifier("pip_sprout","drawable",getPackageName()));
        portrait.setContentDescription("Sprout, your desktop Pip");
        layout.addView(portrait,new LinearLayout.LayoutParams(-1,dp(96)));
        label("My Pip", 32);
        overview=label("Connect to your laptop on the same private Wi-Fi.", 18);
        pairing = field("Paste the save URL from Pip’s Phone tab");
        pairing.setSingleLine(); pairing.setInputType(0x81);
        pairing.setText(getPreferences(0).getString("link", ""));
        button("Connect / refresh status",v -> send("overview",""));
        waveButton=button("Wave at me",v -> send("control","wave"));
        dockButton=button("Dock desktop Pip",v -> send("control",docked?"undock":"dock"));
        connected(false);
        pairing.addTextChangedListener(new android.text.TextWatcher(){
            public void beforeTextChanged(CharSequence s,int start,int count,int after){}
            public void onTextChanged(CharSequence s,int start,int before,int count){connected(false);overview.setText("Connect to verify this address.");}
            public void afterTextChanged(android.text.Editable s){}
        });
        label("On your laptop, open Pip’s desk, choose iPhone, enable the Wi-Fi link and copy the save URL.",16);
        layout=capture;
        label("Capture & chat",32);
        message = field("A question, link, or reason to save this"); message.setMinLines(2);
        attachment=label("",16);
        button("Choose a photo or video",v -> { Intent i=new Intent(Intent.ACTION_OPEN_DOCUMENT); i.setType("*/*"); i.putExtra(Intent.EXTRA_MIME_TYPES,new String[]{"image/png","image/jpeg","video/mp4"}); i.addCategory(Intent.CATEGORY_OPENABLE); startActivityForResult(i,1); });
        button("Save to Pip",v -> send("capture"));
        button("Ask my laptop",v -> send("ask"));
        button("Find a save",v -> send("search"));
        button("Start desk focus",v -> send("focus:on"));
        button("Finish desk focus",v -> send("focus:off"));
        layout=page;
        reply=label("",18); reply.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        Intent in=getIntent();
        boolean sharing=Intent.ACTION_SEND.equals(in.getAction());
        showHome(!sharing);
        if(!sharing && !pairing.getText().toString().isEmpty()) send("overview","");
        if(sharing){
            CharSequence text=in.getCharSequenceExtra(Intent.EXTRA_TEXT); if(text!=null) message.setText(text);
            Uri shared=in.getParcelableExtra(Intent.EXTRA_STREAM); if(shared!=null) attach(shared,in.getType());
        }
    }
    private void showHome(boolean show) {
        home.setVisibility(show?View.VISIBLE:View.GONE);
        capture.setVisibility(show?View.GONE:View.VISIBLE);
    }
    private void connected(boolean value) {
        waveButton.setEnabled(value); dockButton.setEnabled(value);
    }
    private String showOverview(String json, String address) throws Exception {
        org.json.JSONObject info=new org.json.JSONObject(json);
        if(!"Pip".equals(info.getString("companion"))) throw new IOException("This address is not Pip.");
        if(!address.equals(pairing.getText().toString().trim())) return "Address changed. Connect again.";
        getPreferences(0).edit().putString("link",address).apply();
        docked=info.getBoolean("docked");
        dockButton.setText(docked?"Float desktop Pip":"Dock desktop Pip");
        String project=info.getString("project"), next=info.getString("next");
        overview.setText("Connected · "+info.getString("mood")+"\n"+info.getInt("saved")+" saved items · Focus "+(info.getBoolean("focus")?"on":"off")+
                (project.isEmpty()?"":"\nProject: "+project)+(next.isEmpty()?"":"\nNext: "+next));
        connected(true); return "";
    }
    private void attach(Uri uri, String type) {
        if(!"content".equals(uri.getScheme())) {reply.setText("Choose a shared media file.");return;}
        media=uri; mime=type; attachment.setText("Attached  ·  "+type);
    }
    @Override protected void onActivityResult(int request,int result,Intent data) {
        super.onActivityResult(request,result,data);
        if(request==1 && result==RESULT_OK && data!=null && data.getData()!=null) attach(data.getData(),getContentResolver().getType(data.getData()));
    }
    private URL endpoint(String action) throws Exception {
        URI target=new URI(pairing.getText().toString().trim());
        String path=target.getPath(); String host=target.getHost();
        if(host==null || !host.matches("(10\\.|192\\.168\\.|172\\.(1[6-9]|2[0-9]|3[01])\\.)[0-9.]+")
            || !"http".equals(target.getScheme()) || path==null || !path.matches("/capture/[A-Za-z0-9_-]+") || target.getUserInfo()!=null)
            throw new IOException("Paste the private Wi-Fi save URL from the laptop.");
        String[] parts=action.split(":");
        return new URI("http", null, host, target.getPort(), "/"+parts[0]+"/"+path.substring(9)+(parts.length==2?"/"+parts[1]:""), null, null).toURL();
    }
    private void send(String action) { send(action,message.getText().toString().trim()); }
    private void send(String action, String text) {
        if(busy) return;
        final URL url; try { url=endpoint(action); } catch(Exception e){ reply.setText(e.getMessage());return; }
        String address=pairing.getText().toString().trim();
        Uri file=action.equals("capture") ? media:null;
        String type=file==null?"text/plain":mime;
        if(file==null && text.isEmpty() && !action.startsWith("focus") && !action.equals("overview")) {reply.setText("Enter some text first.");return;}
        if(file!=null && !("image/png".equals(type)||"image/jpeg".equals(type)||"video/mp4".equals(type))){reply.setText("Choose a PNG, JPEG or MP4.");return;}
        busy=true; reply.setText("Contacting Pip…");
        worker.execute(() -> {
            HttpURLConnection conn=null;
            try {
                conn=(HttpURLConnection)url.openConnection(); conn.setInstanceFollowRedirects(false);
                conn.setConnectTimeout(6000); conn.setReadTimeout(150000); conn.setRequestMethod("POST"); conn.setDoOutput(true);
                conn.setRequestProperty("Content-Type",type);
                if(file!=null) {
                    conn.setRequestProperty("X-Pip-Note",android.util.Base64.encodeToString(text.getBytes(StandardCharsets.UTF_8),android.util.Base64.NO_WRAP));
                    long limit=("video/mp4".equals(type)?64L:16L)*1024*1024;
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
                } else {byte[] body=text.getBytes(StandardCharsets.UTF_8);conn.setFixedLengthStreamingMode(body.length);try(OutputStream out=conn.getOutputStream()){out.write(body);}}
                int status=conn.getResponseCode();if(status<200 || status>=300)throw new IOException("Laptop returned HTTP "+status+". Check pairing and the local AI.");
                StringBuilder result=new StringBuilder();
                try(BufferedReader reader=new BufferedReader(new InputStreamReader(conn.getInputStream(),StandardCharsets.UTF_8))){String line;while((line=reader.readLine())!=null){result.append(line).append("\n");}}
                runOnUiThread(()->{
                    try {
                        if(action.equals("overview")) reply.setText(showOverview(result.toString(),address));
                        else {
                            reply.setText(result.length()>0?result.toString().trim():action.equals("capture")?"Saved on your laptop.":"Desk focus requested.");
                            if(action.equals("capture")){media=null;attachment.setText("");message.setText("");}
                            if(action.equals("control") || action.startsWith("focus")) overview.postDelayed(()->{if(!isDestroyed() && address.equals(pairing.getText().toString().trim()))send("overview","");},350);
                        }
                    } catch(Exception ex){connected(false);overview.setText("Couldn’t read laptop status.");reply.setText(ex.getMessage());}
                });
            } catch(Exception e){runOnUiThread(()->{if(action.equals("overview")){connected(false);overview.setText("Laptop unavailable. Check pairing and Wi-Fi.");}reply.setText(e.getMessage());});}
            finally {if(conn!=null)conn.disconnect();runOnUiThread(()->busy=false);}
        });
    }
    @Override protected void onDestroy(){worker.shutdown();super.onDestroy();}
}
