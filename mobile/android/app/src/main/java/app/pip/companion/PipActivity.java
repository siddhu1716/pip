package app.pip.companion;

import android.app.Activity;
import android.content.Intent;
import android.content.res.ColorStateList;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.RippleDrawable;
import android.view.Gravity;
import android.view.WindowInsets;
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
    private TextView overview, heroTitle, heroSubtitle;
    private final Button[] tabs = new Button[2];
    private Button dockButton, waveButton;
    private boolean docked;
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
        overview=label("Connect on the same private Wi-Fi.",16);
        pairing=field("Laptop save URL","Paste the link from Pip");
        pairing.setSingleLine(); pairing.setInputType(0x81);
        pairing.setTypeface(Typeface.DEFAULT);
        pairing.setText(getPreferences(0).getString("link", ""));
        button("Connect / refresh status",true,v -> send("overview",""));
        label("On your laptop, enable the private Wi-Fi link in Pip and copy its save URL.",15);
        layout=card(home);
        label("Desktop companion",22);
        waveButton=button("Wave at me",v -> send("control","wave"));
        dockButton=button("Dock desktop Pip",v -> send("control",docked?"undock":"dock"));
        connected(false);
        pairing.addTextChangedListener(new android.text.TextWatcher(){
            public void beforeTextChanged(CharSequence s,int start,int count,int after){}
            public void onTextChanged(CharSequence s,int start,int before,int count){connected(false);overview.setText("Connect to verify this address.");}
            public void afterTextChanged(android.text.Editable s){}
        });
        layout=card(capture);
        label("Send to Pip",22);
        message=field("Message or link","Add a note, paste a link or ask a question"); message.setMinLines(2);
        attachment=label("",16);
        button("Choose a photo or video",v -> { Intent i=new Intent(Intent.ACTION_OPEN_DOCUMENT); i.setType("*/*"); i.putExtra(Intent.EXTRA_MIME_TYPES,new String[]{"image/png","image/jpeg","video/mp4"}); i.addCategory(Intent.CATEGORY_OPENABLE); startActivityForResult(i,1); });
        button("Save to Pip",true,v -> send("capture"));
        button("Ask my laptop",v -> send("ask"));
        button("Find a save",v -> send("search"));
        layout=card(capture);
        label("Focus",22);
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
        if(!"content".equals(uri.getScheme())) {reportResult("Choose a shared media file.");return;}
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
        final URL url; try { url=endpoint(action); } catch(Exception e){ reportResult(e.getMessage());return; }
        String address=pairing.getText().toString().trim();
        Uri file=action.equals("capture") ? media:null;
        String type=file==null?"text/plain":mime;
        if(file==null && text.isEmpty() && !action.startsWith("focus") && !action.equals("overview")) {reportResult("Enter some text first.");return;}
        if(file!=null && !("image/png".equals(type)||"image/jpeg".equals(type)||"video/mp4".equals(type))){reportResult("Choose a PNG, JPEG or MP4.");return;}
        busy=true; reportResult("Contacting Pip…");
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
                        if(action.equals("overview")) reportResult(showOverview(result.toString(),address));
                        else {
                            reportResult(result.length()>0?result.toString().trim():action.equals("capture")?"Saved on your laptop.":"Desk focus requested.");
                            if(action.equals("capture")){media=null;attachment.setText("");message.setText("");}
                            if(action.equals("control") || action.startsWith("focus")) overview.postDelayed(()->{if(!isDestroyed() && address.equals(pairing.getText().toString().trim()))send("overview","");},350);
                        }
                    } catch(Exception ex){connected(false);overview.setText("Couldn’t read laptop status.");reportResult(ex.getMessage());}
                });
            } catch(Exception e){runOnUiThread(()->{if(action.equals("overview")){connected(false);overview.setText("Laptop unavailable. Check pairing and Wi-Fi.");}reportResult(e.getMessage());});}
            finally {if(conn!=null)conn.disconnect();runOnUiThread(()->busy=false);}
        });
    }
    @Override protected void onDestroy(){worker.shutdown();super.onDestroy();}
}
