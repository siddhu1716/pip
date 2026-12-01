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
    private LinearLayout layout;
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
    private void button(String title, View.OnClickListener action) {
        Button button = new Button(this);
        button.setText(title); button.setAllCaps(false); button.setOnClickListener(action); layout.addView(button);
    }
    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        ScrollView scroll = new ScrollView(this);
        layout = new LinearLayout(this); layout.setOrientation(LinearLayout.VERTICAL);
        layout.setPadding(dp(22), dp(48), dp(22), dp(42)); layout.setBackgroundColor(0xfff0f3ff);
        scroll.addView(layout); setContentView(scroll);
        label("Pip", 38); label("Your laptop companion", 18);
        pairing = field("Paste the save URL from Pip’s Phone tab");
        pairing.setSingleLine(); pairing.setInputType(0x81);
        pairing.setText(getPreferences(0).getString("link", ""));
        button("Pair laptop", v -> { try { endpoint("capture"); getPreferences(0).edit().putString("link",pairing.getText().toString().trim()).apply(); reply.setText("Address saved. Keep the laptop and phone on the same private Wi-Fi."); } catch(Exception e){ reply.setText(e.getMessage()); }});
        message = field("A question, link, or reason to save this"); message.setMinLines(2);
        attachment=label("",16);
        button("Choose a photo or video",v -> { Intent i=new Intent(Intent.ACTION_OPEN_DOCUMENT); i.setType("*/*"); i.putExtra(Intent.EXTRA_MIME_TYPES,new String[]{"image/png","image/jpeg","video/mp4"}); i.addCategory(Intent.CATEGORY_OPENABLE); startActivityForResult(i,1); });
        button("Save to Pip",v -> send("capture"));
        button("Ask my laptop",v -> send("ask"));
        button("Find a save",v -> send("search"));
        button("Start desk focus",v -> send("focus:on"));
        button("Finish desk focus",v -> send("focus:off"));
        reply=label("",18); reply.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        Intent in=getIntent();
        if(Intent.ACTION_SEND.equals(in.getAction())){
            CharSequence text=in.getCharSequenceExtra(Intent.EXTRA_TEXT); if(text!=null) message.setText(text);
            Uri shared=in.getParcelableExtra(Intent.EXTRA_STREAM); if(shared!=null) attach(shared,in.getType());
        }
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
    private void send(String action) {
        if(busy) return;
        final URL url; try { url=endpoint(action); } catch(Exception e){ reply.setText(e.getMessage());return; }
        String text=message.getText().toString().trim();
        Uri file=action.equals("capture") ? media:null;
        String type=file==null?"text/plain":mime;
        if(file==null && text.isEmpty() && !action.startsWith("focus")) {reply.setText("Enter some text first.");return;}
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
                runOnUiThread(()->{reply.setText(result.length()>0?result.toString().trim():action.equals("capture")?"Saved on your laptop.":"Desk focus updated.");if(action.equals("capture")){media=null;attachment.setText("");message.setText("");}});
            } catch(Exception e){runOnUiThread(()->reply.setText(e.getMessage()));}
            finally {if(conn!=null)conn.disconnect();runOnUiThread(()->busy=false);}
        });
    }
    @Override protected void onDestroy(){worker.shutdown();super.onDestroy();}
}
