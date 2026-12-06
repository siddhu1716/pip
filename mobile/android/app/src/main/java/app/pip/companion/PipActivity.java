package app.pip.companion;

import android.app.Activity;
import android.content.ActivityNotFoundException;
import android.content.Context;
import android.content.Intent;
import android.content.res.ColorStateList;
import android.content.res.Configuration;
import android.database.Cursor;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Rect;
import android.graphics.Typeface;
import android.graphics.drawable.Drawable;
import android.graphics.drawable.GradientDrawable;
import android.graphics.drawable.RippleDrawable;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.provider.MediaStore;
import android.provider.OpenableColumns;
import android.text.Editable;
import android.text.InputType;
import android.text.TextUtils;
import android.text.TextWatcher;
import android.text.format.Formatter;
import android.util.LruCache;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.WindowInsets;
import android.view.inputmethod.InputMethodManager;
import android.widget.*;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.*;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import javax.net.ssl.*;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

/** The chat with Pip. Settings holds pairing, delivery details and the laptop's status. */
public final class PipActivity extends Activity {
    static final String SETTINGS = "app.pip.companion.extra.SETTINGS";
    private static final String HOW_TO_PAIR = "On your laptop open Pip Desk → Phone → Pair a phone, then scan the code.";
    private static final String OLD_LINK = "This pairing link is from an older Pip. On your laptop, open Pip Desk, choose Phone, then Pair a phone, and scan the new code.";
    private static final String ASLEEP = "Your laptop seems to be asleep. Ask again when it's awake. Anything you send will wait for it.";
    private static final Pattern WEB = Pattern.compile("https?://\\S+",Pattern.CASE_INSENSITIVE);
    private static final int PICK = 1, CAMERA = 2;
    /** Choose your Pip: the same three looks as the website and Pip Desk. Pip is the default. */
    private static final String[] LOOKS = {"pip","sprout","robot"}, LOOK_NAMES = {"Pip","Sprout","Robot"};
    private static final int[] LOOK_PICTURES = {R.drawable.pip_look_pip,R.drawable.pip_sprout,R.drawable.pip_look_robot};
    private final ExecutorService worker = Executors.newSingleThreadExecutor(), keeper = Executors.newSingleThreadExecutor();
    private final Handler handler = new Handler(Looper.getMainLooper());
    private final List<Outbox.Entry> entries = new ArrayList<>();
    private final LruCache<String,Bitmap> pictures = new LruCache<String,Bitmap>((int)Math.min(Runtime.getRuntime().maxMemory()/8,32L<<20)) {
        @Override protected int sizeOf(String item, Bitmap picture) { return picture.getByteCount(); }
    };
    private final Runnable changed = this::render;
    private final Runnable retry = new Runnable() {
        @Override public void run() {
            if(!Outbox.waiting(PipActivity.this).isEmpty()) Outbox.deliver(PipActivity.this);
            handler.postDelayed(this,20000);
        }
    };
    private final BaseAdapter adapter = new BaseAdapter() {
        @Override public int getCount() { return entries.size(); }
        @Override public Object getItem(int position) { return entries.get(position); }
        @Override public long getItemId(int position) { return position; }
        @Override public View getView(int position, View reused, ViewGroup parent) { return row(entries.get(position)); }
    };
    private EditText pairing, message;
    private TextView headline, overview, outcome, unavailable, delivery, chipLabel;
    private LinearLayout layout, chat, settings, chip, tray;
    private RadioGroup looks;
    private ListView thread;
    private Button refreshButton, focusButton, pairFirst, retryNow, removeRefused;
    private ImageButton send;
    private ImageView chipPicture, portrait, welcomePortrait;
    private Uri attached;
    private File photo, attachedFile;
    private String attachedType, laptopStatus;
    private boolean busy, focusing, dark;

    /** The laptop answered, but not with what was asked for. */
    private static final class Answer extends Exception {
        Answer(String problem) { super(problem); }
    }
    private interface Reply { void accept(JSONObject reply) throws JSONException; }
    private interface Failure { void accept(String problem, boolean asleep); }

    private int dp(int n) { return (int)(n * getResources().getDisplayMetrics().density + .5f); }
    private GradientDrawable surface(int color, int radius, boolean border) {
        GradientDrawable shape = new GradientDrawable();
        shape.setColor(getColor(color));
        shape.setCornerRadius(dp(radius));
        if (border) shape.setStroke(dp(1), getColor(R.color.pip_line));
        return shape;
    }
    private GradientDrawable oval(int color) {
        GradientDrawable shape = new GradientDrawable();
        shape.setShape(GradientDrawable.OVAL);
        shape.setColor(getColor(color));
        return shape;
    }
    private LinearLayout.LayoutParams spaced(int gap) {
        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(-1, -2);
        params.topMargin = dp(gap);
        return params;
    }
    private LinearLayout.LayoutParams centered(int gap) {
        LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(-2, -2);
        params.topMargin = dp(gap);
        params.gravity = Gravity.CENTER_HORIZONTAL;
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
    private Button pill(String title, boolean primary, View.OnClickListener action) {
        Button button = new Button(this);
        styleButton(button, primary, false);
        button.setText(title); button.setOnClickListener(action);
        return button;
    }
    /** A round 48 dp control with a symbol, named for accessibility. */
    private Button round(String symbol, String name, View.OnClickListener action) {
        Button button = new Button(this);
        GradientDrawable ring = oval(R.color.pip_card);
        ring.setStroke(dp(1), getColor(R.color.pip_line));
        button.setBackground(new RippleDrawable(ColorStateList.valueOf(0x304f815c),ring,null));
        button.setStateListAnimator(null);
        button.setText(symbol); button.setTextSize(22); button.setTextColor(getColor(R.color.pip_ink));
        button.setContentDescription(name); button.setTooltipText(name);
        button.setMinWidth(0); button.setMinimumWidth(0); button.setMinHeight(0); button.setMinimumHeight(0);
        button.setPadding(0,0,0,0);
        button.setOnClickListener(action);
        return button;
    }
    private ImageButton icon(int image, String name, View.OnClickListener action) {
        ImageButton button = new ImageButton(this);
        button.setImageResource(image);
        button.setImageTintList(ColorStateList.valueOf(getColor(R.color.pip_ink)));
        button.setBackground(new RippleDrawable(ColorStateList.valueOf(0x304f815c),null,null));
        button.setContentDescription(name); button.setTooltipText(name);
        button.setOnClickListener(action);
        return button;
    }
    private LinearLayout card(LinearLayout page) {
        LinearLayout box=column();
        box.setBackground(surface(R.color.pip_card,18,true));
        box.setPadding(dp(18),dp(12),dp(18),dp(18));
        page.addView(box,spaced(14));
        return box;
    }

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        FrameLayout root = new FrameLayout(this);
        root.setBackgroundColor(getColor(R.color.pip_paper));
        if (android.os.Build.VERSION.SDK_INT >= 30) {
            getWindow().setDecorFitsSystemWindows(false);
            root.setOnApplyWindowInsetsListener((view,insets)->{
                android.graphics.Insets bars=insets.getInsets(WindowInsets.Type.systemBars() | WindowInsets.Type.displayCutout() | WindowInsets.Type.ime());
                view.setPadding(bars.left,bars.top,bars.right,bars.bottom);
                return insets;
            });
        }
        dark=(getResources().getConfiguration().uiMode & Configuration.UI_MODE_NIGHT_MASK)==Configuration.UI_MODE_NIGHT_YES;
        getWindow().getDecorView().setSystemUiVisibility(dark ? 0 : View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR | View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR);
        getWindow().setStatusBarColor(getColor(R.color.pip_paper));
        getWindow().setNavigationBarColor(getColor(R.color.pip_paper));
        setContentView(root);
        int gutter=dp(getResources().getConfiguration().screenWidthDp>=600 ? 32 : 16);
        chat=chat(gutter);
        settings=settings(gutter);
        root.addView(chat,new FrameLayout.LayoutParams(-1,-1));
        root.addView(settings,new FrameLayout.LayoutParams(-1,-1));
        if(state!=null) {
            message.setText(state.getString("message",""));
            String taking=state.getString("photo"), file=state.getString("attachedFile");
            if(taking!=null) photo=new File(taking);
            Uri kept=state.getParcelable("attached");
            if(kept!=null) attach(kept,state.getString("attachedType"),file==null ? null : new File(file));
            openSettings(state.getBoolean("settings"));
        } else {
            // Photos taken in the chat but never sent or removed.
            long old=System.currentTimeMillis()-86400000L;
            File[] photos=CameraFiles.folder(this).listFiles();
            if(photos!=null) for(File taken:photos) if(taken.lastModified()<old) taken.delete();
        }
        Intent in=getIntent();
        // Recreating this screen, or reopening it from Recents, delivers the used pairing link again.
        if(state==null && Intent.ACTION_VIEW.equals(in.getAction()) && in.getData()!=null && (in.getFlags() & Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY)==0){
            openSettings(true);
            pairing.setText(in.getDataString());
            // A link opened from a web page or message must not silently replace a working pairing.
            if(Link.paired(this)) showOutcome("This phone is already paired with "+Link.name(this)+". Tap Pair to replace that pairing.");
            else pair(in.getDataString());
        } else {
            if(state==null && in.getBooleanExtra(SETTINGS,false)) openSettings(true);
            refresh();
        }
        updateSend();
    }

    private LinearLayout chat(int gutter) {
        LinearLayout screen=column();
        LinearLayout bar=new LinearLayout(this);
        bar.setGravity(Gravity.CENTER_VERTICAL);
        bar.setPadding(gutter,dp(6),dp(4),dp(6));
        LinearLayout who=new LinearLayout(this);
        who.setGravity(Gravity.CENTER_VERTICAL);
        who.setMinimumHeight(dp(48));
        who.setOnClickListener(v -> openSettings(true));
        portrait=new ImageView(this);
        portrait.setImageResource(LOOK_PICTURES[look()]);
        portrait.setScaleType(ImageView.ScaleType.FIT_CENTER);
        portrait.setBackground(oval(R.color.pip_pear));
        portrait.setPadding(dp(3),dp(3),dp(3),dp(3));
        portrait.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
        who.addView(portrait,new LinearLayout.LayoutParams(dp(40),dp(40)));
        LinearLayout names=column();
        names.setPadding(dp(10),0,dp(8),0);
        TextView title=text("Pip",22,R.color.pip_ink);
        title.setTypeface(Typeface.SERIF,Typeface.BOLD);
        names.addView(title);
        headline=text("",13,R.color.pip_muted);
        headline.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        names.addView(headline);
        who.addView(names,new LinearLayout.LayoutParams(0,-2,1));
        bar.addView(who,new LinearLayout.LayoutParams(0,-2,1));
        focusButton=pill("Focus",false,v -> focus(!focusing));
        bar.addView(focusButton,new LinearLayout.LayoutParams(-2,-2));
        bar.addView(icon(R.drawable.pip_gear,"Settings",v -> openSettings(true)),new LinearLayout.LayoutParams(dp(48),dp(48)));
        screen.addView(bar);
        View rule=new View(this);
        rule.setBackgroundColor(getColor(R.color.pip_line));
        screen.addView(rule,new LinearLayout.LayoutParams(-1,dp(1)));

        FrameLayout area=new FrameLayout(this);
        thread=new ListView(this);
        thread.setDivider(null);
        thread.setSelector(android.R.color.transparent);
        thread.setStackFromBottom(true);
        thread.setTranscriptMode(ListView.TRANSCRIPT_MODE_NORMAL);
        thread.setItemsCanFocus(true);
        thread.setClipToPadding(false);
        thread.setPadding(gutter,dp(8),gutter,dp(8));
        thread.setAdapter(adapter);
        area.addView(thread,new FrameLayout.LayoutParams(-1,-1));
        View empty=welcome();
        area.addView(empty,new FrameLayout.LayoutParams(-1,-1));
        thread.setEmptyView(empty);
        screen.addView(area,new LinearLayout.LayoutParams(-1,0,1));

        chip=new LinearLayout(this);
        chip.setGravity(Gravity.CENTER_VERTICAL);
        chip.setBackground(surface(R.color.pip_card,16,true));
        chip.setPadding(dp(6),dp(4),dp(4),dp(4));
        chip.setVisibility(View.GONE);
        chipPicture=new ImageView(this);
        chipPicture.setScaleType(ImageView.ScaleType.CENTER_CROP);
        chipPicture.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
        chip.addView(chipPicture,new LinearLayout.LayoutParams(dp(40),dp(40)));
        chipLabel=text("",15,R.color.pip_ink);
        chipLabel.setSingleLine();
        chipLabel.setEllipsize(TextUtils.TruncateAt.MIDDLE);
        chipLabel.setPadding(dp(10),0,dp(4),0);
        chip.addView(chipLabel,new LinearLayout.LayoutParams(0,-2,1));
        chip.addView(round("×","Remove attachment",v -> detach()),new LinearLayout.LayoutParams(dp(48),dp(48)));
        LinearLayout.LayoutParams chipPlace=new LinearLayout.LayoutParams(-1,-2);
        chipPlace.setMargins(gutter,dp(6),gutter,0);
        screen.addView(chip,chipPlace);

        tray=new LinearLayout(this);
        tray.setPadding(gutter,dp(6),gutter,0);
        tray.setVisibility(View.GONE);
        tray.addView(pill("Take photo",false,v -> {showTray(false);takePhoto();}),new LinearLayout.LayoutParams(0,-2,1));
        LinearLayout.LayoutParams beside=new LinearLayout.LayoutParams(0,-2,1);
        beside.leftMargin=dp(8);
        tray.addView(pill("Photo or video",false,v -> {showTray(false);pick();}),beside);
        screen.addView(tray);

        LinearLayout composer=new LinearLayout(this);
        composer.setGravity(Gravity.BOTTOM);
        composer.setPadding(gutter,dp(8),gutter,dp(10));
        composer.addView(round("+","Attach",v -> showTray(tray.getVisibility()!=View.VISIBLE)),new LinearLayout.LayoutParams(dp(48),dp(48)));
        message=new EditText(this);
        message.setId(View.generateViewId());
        TextView name=text("Message",15,R.color.pip_ink);
        name.setLabelFor(message.getId());
        name.setVisibility(View.GONE);
        composer.addView(name);
        message.setHint("Message Pip");
        message.setTextSize(16);
        message.setTextColor(getColor(R.color.pip_ink));
        message.setHintTextColor(getColor(R.color.pip_muted));
        message.setBackground(surface(R.color.pip_card,24,true));
        message.setPadding(dp(16),dp(12),dp(16),dp(12));
        message.setMinHeight(dp(48));
        message.setMaxLines(6);
        message.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_MULTI_LINE | InputType.TYPE_TEXT_FLAG_CAP_SENTENCES);
        message.addTextChangedListener(new TextWatcher() {
            @Override public void beforeTextChanged(CharSequence s, int start, int count, int after) {}
            @Override public void onTextChanged(CharSequence s, int start, int before, int count) {}
            @Override public void afterTextChanged(Editable s) { updateSend(); }
        });
        LinearLayout.LayoutParams field=new LinearLayout.LayoutParams(0,-2,1);
        field.setMargins(dp(8),0,dp(8),0);
        composer.addView(message,field);
        send=icon(R.drawable.pip_send,"Send",v -> submit());
        composer.addView(send,new LinearLayout.LayoutParams(dp(48),dp(48)));
        screen.addView(composer);
        return screen;
    }

    private View welcome() {
        ScrollView scroll=new ScrollView(this);
        scroll.setFillViewport(true);
        LinearLayout box=column();
        box.setGravity(Gravity.CENTER);
        box.setPadding(dp(32),dp(24),dp(32),dp(24));
        welcomePortrait=new ImageView(this);
        welcomePortrait.setImageResource(LOOK_PICTURES[look()]);
        welcomePortrait.setScaleType(ImageView.ScaleType.FIT_CENTER);
        welcomePortrait.setBackground(oval(R.color.pip_pear));
        welcomePortrait.setPadding(dp(8),dp(8),dp(8),dp(8));
        welcomePortrait.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
        box.addView(welcomePortrait,new LinearLayout.LayoutParams(dp(96),dp(96)));
        TextView title=text("Send Pip anything",24,R.color.pip_ink);
        title.setTypeface(Typeface.SERIF,Typeface.BOLD);
        title.setGravity(Gravity.CENTER);
        box.addView(title,centered(16));
        TextView body=text("Screenshots, reels, links and notes go to your laptop. Ask a question to find them later.",16,R.color.pip_muted);
        body.setGravity(Gravity.CENTER);
        box.addView(body,centered(8));
        pairFirst=pill("Pair with your laptop",true,v -> openSettings(true));
        box.addView(pairFirst,centered(20));
        scroll.addView(box);
        return scroll;
    }

    private LinearLayout settings(int gutter) {
        LinearLayout screen=column();
        screen.setVisibility(View.GONE);
        LinearLayout top=new LinearLayout(this);
        top.setGravity(Gravity.CENTER_VERTICAL);
        top.setPadding(gutter,dp(8),gutter,dp(4));
        TextView title=text("Settings",29,R.color.pip_ink);
        title.setTypeface(Typeface.SERIF,Typeface.BOLD);
        top.addView(title,new LinearLayout.LayoutParams(0,-2,1));
        top.addView(pill("Done",false,v -> openSettings(false)),new LinearLayout.LayoutParams(-2,-2));
        screen.addView(top);
        ScrollView scroll=new ScrollView(this);
        LinearLayout page=column();
        page.setPadding(gutter,0,gutter,dp(28));
        scroll.addView(page);
        screen.addView(scroll,new LinearLayout.LayoutParams(-1,0,1));
        layout=card(page);
        label("Your laptop",22);
        overview=label("",16);
        pairing=field("Pairing link","Paste the pip://pair link");
        pairing.setSingleLine(); pairing.setInputType(0x81);
        pairing.setTypeface(Typeface.DEFAULT);
        button("Pair",true,v -> pair(pairing.getText().toString()));
        label(HOW_TO_PAIR+" You can also paste its link here.",15);
        outcome=label("",16);
        outcome.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        outcome.setVisibility(View.GONE);
        refreshButton=button("Refresh status",v -> refresh());
        unavailable=label("",15);
        layout=card(page);
        label("Delivery",22);
        delivery=label("",16);
        retryNow=button("Retry now",v -> Outbox.retry(this));
        removeRefused=button("Remove refused",v -> Outbox.removeRefused(this));
        layout=card(page);
        label("Choose your Pip",22);
        looks=new RadioGroup(this);
        looks.setOrientation(LinearLayout.HORIZONTAL);
        for(int i=0;i<LOOKS.length;i++) {
            RadioButton option=new RadioButton(this);
            option.setId(View.generateViewId());
            option.setTag(i);
            option.setButtonDrawable(null);
            option.setText(LOOK_NAMES[i]);
            option.setGravity(Gravity.CENTER);
            Drawable preview=getDrawable(LOOK_PICTURES[i]);
            preview.setBounds(0,0,dp(44),dp(44));
            option.setCompoundDrawablesRelative(null,preview,null,null);
            option.setCompoundDrawablePadding(dp(2));
            option.setChecked(i==look());
            RadioGroup.LayoutParams place=new RadioGroup.LayoutParams(0,-2,1);
            if(i>0) place.leftMargin=dp(8);
            looks.addView(option,place);
        }
        looks.setOnCheckedChangeListener((group,id) -> {
            getSharedPreferences("look",MODE_PRIVATE).edit().putString("look",LOOKS[(int)group.findViewById(id).getTag()]).apply();
            showLook();
        });
        layout.addView(looks,spaced(10));
        TextView where=text("Pip looks this way on this phone.",15,R.color.pip_muted);
        layout.addView(where,spaced(8));
        showLook();
        return screen;
    }

    private int look() {
        String chosen=getSharedPreferences("look",MODE_PRIVATE).getString("look",LOOKS[0]);
        for(int i=0;i<LOOKS.length;i++) if(LOOKS[i].equals(chosen)) return i;
        return 0;
    }
    private void showLook() {
        int chosen=look();
        portrait.setImageResource(LOOK_PICTURES[chosen]);
        welcomePortrait.setImageResource(LOOK_PICTURES[chosen]);
        for(int i=0;i<looks.getChildCount();i++) {
            RadioButton option=(RadioButton)looks.getChildAt(i);
            styleButton(option,false,option.isChecked());
            option.setPadding(dp(6),dp(10),dp(6),dp(10));
        }
    }

    @Override protected void onStart() {
        super.onStart();
        Outbox.listen(changed);
        render();
        Outbox.deliver(this);
        handler.postDelayed(retry,20000);
    }
    @Override protected void onStop() {
        handler.removeCallbacks(retry);
        Outbox.unlisten(changed);
        super.onStop();
    }
    @Override protected void onDestroy(){handler.removeCallbacksAndMessages(null);worker.shutdown();keeper.shutdown();super.onDestroy();}
    @Override protected void onSaveInstanceState(Bundle state) {
        super.onSaveInstanceState(state);
        state.putString("message",message.getText().toString());
        state.putParcelable("attached",attached);
        state.putString("attachedType",attachedType);
        state.putString("attachedFile",attachedFile==null ? null : attachedFile.getPath());
        state.putString("photo",photo==null ? null : photo.getPath());
        state.putBoolean("settings",settings.getVisibility()==View.VISIBLE);
    }
    @Override protected void onNewIntent(Intent intent) {
        super.onNewIntent(intent);
        setIntent(intent);
        if(intent.getBooleanExtra(SETTINGS,false)) openSettings(true);
    }
    @Override public void onBackPressed() {
        if(settings.getVisibility()==View.VISIBLE) openSettings(false);
        else if(tray.getVisibility()==View.VISIBLE) showTray(false);
        else super.onBackPressed();
    }

    private void openSettings(boolean open) {
        settings.setVisibility(open?View.VISIBLE:View.GONE);
        chat.setVisibility(open?View.GONE:View.VISIBLE);
        if(open) {
            showTray(false);
            getSystemService(InputMethodManager.class).hideSoftInputFromWindow(message.getWindowToken(),0);
        }
        render();
    }
    private void showTray(boolean open) { tray.setVisibility(open?View.VISIBLE:View.GONE); }
    private void toLatest() { thread.post(() -> {if(adapter.getCount()>0) thread.setSelection(adapter.getCount()-1);}); }
    private void ui(Runnable change) { runOnUiThread(() -> {if(!isDestroyed()) change.run();}); }

    private void render() {
        if(isDestroyed()) return;
        entries.clear();
        entries.addAll(Outbox.history(this));
        adapter.notifyDataSetChanged();
        boolean linked=Link.paired(this);
        String name=Link.name(this);
        int waiting=Outbox.waiting(this).size();
        headline.setText(!linked ? "Not paired · Tap to pair"
            : Outbox.pairAgain(this) ? "Pair again"
            : Outbox.sending()!=null ? "Sending to "+name+"…"
            : waiting>0 && Outbox.stalled(this) ? waiting+" waiting · sends when "+name+" is awake"
            : Outbox.reachable() ? "Connected to "+name : "Paired with "+name);
        pairFirst.setVisibility(linked?View.GONE:View.VISIBLE);
        showPairing();
        int refused=Outbox.refusedCount(this), others=Outbox.others(this);
        List<String> lines=new ArrayList<>();
        lines.add(waiting==0 ? "Nothing is waiting to send." : waiting+" waiting to send to "+name+".");
        if(others>0) lines.add("Other captures are waiting for their original laptop.");
        if(refused>0) lines.add(refused==1 ? "Your laptop couldn't save 1 capture." : "Your laptop couldn't save "+refused+" captures.");
        delivery.setText(TextUtils.join("\n",lines));
        retryNow.setVisibility(waiting>0?View.VISIBLE:View.GONE);
        removeRefused.setVisibility(refused>0?View.VISIBLE:View.GONE);
    }
    private void showPairing() {
        boolean linked=Link.paired(this);
        overview.setText(linked ? (laptopStatus!=null ? laptopStatus : "Paired with "+Link.name(this)+".")
            : getPreferences(0).contains("link") ? OLD_LINK : "Not paired yet.");
        Set<String> features=Link.features(this);
        String[] offers={"capture","search","ask","focus"}, uses={"saving","finding saves","asking questions","desk focus"};
        List<String> missing=new ArrayList<>();
        for(int i=0;i<offers.length;i++) if(linked && !features.contains(offers[i])) missing.add(uses[i]);
        refreshButton.setVisibility(features.contains("state")?View.VISIBLE:View.GONE);
        unavailable.setText(missing.isEmpty()?"":"Your laptop doesn't offer "+TextUtils.join(" or ",missing)+" yet.");
        unavailable.setVisibility(missing.isEmpty()?View.GONE:View.VISIBLE);
        focusButton.setVisibility(linked && features.contains("focus")?View.VISIBLE:View.GONE);
        styleButton(focusButton,false,focusing);
        focusButton.setText(focusing?"Finish focus":"Focus");
    }
    private void showOutcome(String text) {
        outcome.setText(text);
        outcome.setVisibility(text.isEmpty()?View.GONE:View.VISIBLE);
        if (text.isEmpty() || "Contacting Pip…".equals(text)) return;
        outcome.post(() -> {
            if (!isDestroyed()) outcome.requestRectangleOnScreen(new Rect(0, 0, outcome.getWidth(), outcome.getLineHeight()), true);
        });
    }
    private void updateSend() {
        boolean ready=attached!=null || message.getText().toString().trim().length()>0;
        send.setEnabled(ready);
        send.setBackground(new RippleDrawable(ColorStateList.valueOf(0x304f815c),oval(ready?R.color.pip_pine:R.color.pip_line),null));
        send.setImageTintList(ColorStateList.valueOf(getColor(ready?R.color.pip_on_pine:R.color.pip_muted)));
    }

    private View row(Outbox.Entry entry) {
        boolean mine=entry.mine();
        // Pine would sink into the dark background, so outgoing bubbles turn pear in dark mode, as on iPhone.
        int fill=dark?R.color.pip_pear:R.color.pip_pine, ink=mine?(dark?R.color.pip_pine:R.color.pip_on_pine):R.color.pip_ink;
        int widest=(int)(getResources().getDisplayMetrics().widthPixels*.72f);
        String type=entry.type==null?"":entry.type;
        LinearLayout row=column();
        row.setGravity(mine?Gravity.END:Gravity.START);
        row.setPadding(0,dp(4),0,dp(4));
        // A message isn't a button. The list would otherwise announce each one as clickable.
        row.setAccessibilityDelegate(new View.AccessibilityDelegate());
        LinearLayout bubble=column();
        bubble.setBackground(mine?surface(fill,18,false):surface(R.color.pip_card,18,true));
        bubble.setPadding(dp(14),dp(10),dp(14),dp(10));
        if(type.startsWith("image/")) {
            Bitmap picture=picture(entry.item);
            if(picture!=null) {
                ImageView image=new ImageView(this);
                image.setImageBitmap(picture);
                image.setAdjustViewBounds(true);
                image.setMaxWidth(dp(220));
                image.setMaxHeight(dp(320));
                image.setContentDescription("Photo");
                bubble.addView(image,new LinearLayout.LayoutParams(-2,-2));
            } else bubble.addView(words("Photo",ink,widest));
        } else if(type.startsWith("video/")) bubble.addView(words("Video · "+Formatter.formatShortFileSize(this,entry.size),ink,widest));
        if(!entry.text.isEmpty()) bubble.addView(words(entry.text,ink,widest));
        String host=mine && type.equals("text/plain") ? host(entry.text) : null;
        if(host!=null) {
            TextView site=words(host,dark?R.color.pip_pine:R.color.pip_pear,widest);
            site.setTextSize(13);
            bubble.addView(site);
        }
        if("pair".equals(entry.action)) {
            LinearLayout.LayoutParams gap=new LinearLayout.LayoutParams(-2,-2);
            gap.topMargin=dp(8);
            bubble.addView(pill("Pair with your laptop",true,v -> openSettings(true)),gap);
        }
        row.addView(bubble,new LinearLayout.LayoutParams(-2,-2));
        if(mine && entry.status!=null) {
            LinearLayout line=new LinearLayout(this);
            line.setGravity(Gravity.CENTER_VERTICAL);
            line.addView(text(state(entry),12,R.color.pip_muted));
            if("refused".equals(entry.status)) {
                LinearLayout.LayoutParams gap=new LinearLayout.LayoutParams(-2,-2);
                gap.leftMargin=dp(8);
                line.addView(pill("Remove",false,v -> Outbox.remove(this,entry)),gap);
            }
            LinearLayout.LayoutParams under=new LinearLayout.LayoutParams(-2,-2);
            under.topMargin=dp(2);
            row.addView(line,under);
        }
        return row;
    }
    private TextView words(String value, int color, int widest) {
        TextView view=text(value,16,color);
        view.setMaxWidth(widest);
        // A bubble is as wide as its widest line. Matching its width would clip text wrapped beside a button or photo.
        view.setLayoutParams(new LinearLayout.LayoutParams(-2,-2));
        return view;
    }
    private static String state(Outbox.Entry entry) {
        if("delivered".equals(entry.status)) return "Delivered ✓";
        if("refused".equals(entry.status)) return "Your laptop couldn't save this";
        String now=Outbox.sending();
        return now!=null && now.equals(entry.item) ? "Sending…" : "Waiting";
    }
    private static String host(String text) {
        Matcher web=WEB.matcher(text);
        return web.find() ? Uri.parse(web.group()).getHost() : null;
    }
    private Bitmap picture(String item) {
        Bitmap picture=pictures.get(item);
        if(picture==null) {
            picture=BitmapFactory.decodeFile(Outbox.thumbnail(this,item).getPath());
            if(picture!=null) pictures.put(item,picture);
        }
        return picture;
    }

    private void submit() {
        String text=message.getText().toString().trim();
        if(!Link.paired(this)) {Outbox.say(this,Outbox.PAIR_FIRST,"pair");toLatest();return;}
        if(attached==null && text.endsWith("?")) {ask(text);return;}
        if(!Link.offers(this,"capture")) {Outbox.say(this,"Your laptop doesn't offer saving yet.",null);toLatest();return;}
        capture(text);
    }
    private void ask(String question) {
        String route=Link.offers(this,"ask") ? "ask" : "search";
        Outbox.asked(this,question);
        message.setText("");
        toLatest();
        Context app=getApplicationContext();
        if(!Link.offers(this,route)) {Outbox.say(app,"Your laptop doesn't offer finding saves yet.",null);return;}
        call(route,Collections.singletonMap("query",question),
            reply -> Outbox.say(app,reply.getString("result"),null),
            (problem,asleep) -> Outbox.say(app,asleep ? ASLEEP : problem,null));
    }
    /** Keeps the message, and any attachment, on this phone for the laptop, then starts sending. */
    private void capture(String note) {
        Uri file=attached;
        String type=attachedType;
        File taken=attachedFile;
        Context app=getApplicationContext();
        // As in any chat, the message leaves the composer at once. It comes back if Pip can't keep it.
        attachedFile=null;
        detach();
        message.setText("");
        keeper.execute(() -> {
            String problem=null;
            try {
                if(file==null) Outbox.text(app,note);
                else {
                    try(InputStream input=app.getContentResolver().openInputStream(file)){
                        if(input==null) throw new IOException("The shared file is unavailable.");
                        Outbox.media(app,input,type,note);
                    }
                }
                if(taken!=null) taken.delete();
                Outbox.deliver(app);
            } catch(IOException | RuntimeException e) {
                // Another app's provider can fail in any way, with or without a message.
                problem=e.getMessage()!=null ? e.getMessage() : "The shared file is unavailable.";
            }
            String failed=problem;
            if(failed!=null) Outbox.say(app,failed,null);
            ui(() -> {
                if(failed!=null) {
                    if(message.getText().length()==0) message.setText(note);
                    if(attached==null && file!=null) attach(file,type,taken);
                }
                toLatest();
            });
        });
    }

    private void pick() {
        Intent choose=new Intent(Intent.ACTION_OPEN_DOCUMENT);
        choose.setType("*/*");
        choose.putExtra(Intent.EXTRA_MIME_TYPES,Outbox.MEDIA.toArray(new String[0]));
        choose.addCategory(Intent.CATEGORY_OPENABLE);
        startActivityForResult(choose,PICK);
    }
    /** The phone's camera app writes the photo into Pip's cache through CameraFiles. Pip never opens the camera itself. */
    private void takePhoto() {
        photo=new File(CameraFiles.folder(this),UUID.randomUUID()+".jpg");
        Intent camera=new Intent(MediaStore.ACTION_IMAGE_CAPTURE).putExtra(MediaStore.EXTRA_OUTPUT,CameraFiles.uri(photo))
            .addFlags(Intent.FLAG_GRANT_WRITE_URI_PERMISSION | Intent.FLAG_GRANT_READ_URI_PERMISSION);
        try {startActivityForResult(camera,CAMERA);}
        catch(ActivityNotFoundException e) {photo=null;Outbox.say(this,"This phone has no camera app.",null);toLatest();}
    }
    @Override protected void onActivityResult(int request,int result,Intent data) {
        super.onActivityResult(request,result,data);
        if(request==PICK && result==RESULT_OK && data!=null && data.getData()!=null) attach(data.getData(),getContentResolver().getType(data.getData()),null);
        if(request==CAMERA && photo!=null) {
            File taken=photo;
            photo=null;
            if(result==RESULT_OK && taken.length()>0) attach(CameraFiles.uri(taken),"image/jpeg",taken);
            else taken.delete();
        }
    }
    /** Shows a chosen photo or video above the message. A photo taken in the chat is `file`, removed once sent or dropped. */
    private void attach(Uri uri, String type, File file) {
        if(!"content".equals(uri.getScheme()) || !Outbox.MEDIA.contains(type)) {Outbox.say(this,"Choose a PNG, JPEG, MP4 or MOV.",null);toLatest();return;}
        detach();
        attached=uri; attachedType=type; attachedFile=file;
        boolean picture=type.startsWith("image/");
        chipPicture.setImageDrawable(null);
        chipPicture.setVisibility(picture?View.VISIBLE:View.GONE);
        chipLabel.setText(picture?"Photo":"Video");
        chip.setVisibility(View.VISIBLE);
        updateSend();
        Context app=getApplicationContext();
        int size=dp(80);
        new Thread(() -> {
            String label=file!=null ? "Photo" : describe(app,uri,type);
            Bitmap preview=picture ? Outbox.preview(() -> app.getContentResolver().openInputStream(uri),size) : null;
            ui(() -> {
                if(!uri.equals(attached)) return;
                chipLabel.setText(label);
                chipPicture.setImageBitmap(preview);
            });
        },"Pip attachment").start();
    }
    private void detach() {
        if(attachedFile!=null) attachedFile.delete();
        attached=null; attachedType=null; attachedFile=null;
        chipPicture.setImageDrawable(null);
        chip.setVisibility(View.GONE);
        updateSend();
    }
    private static String describe(Context app, Uri uri, String type) {
        String name=null;
        long size=-1;
        try(Cursor found=app.getContentResolver().query(uri,new String[]{OpenableColumns.DISPLAY_NAME,OpenableColumns.SIZE},null,null,null)){
            if(found!=null && found.moveToFirst()) {
                if(!found.isNull(0)) name=found.getString(0);
                if(!found.isNull(1)) size=found.getLong(1);
            }
        } catch(RuntimeException e) {
            // Some apps can't describe what they share. The chip then says "Photo" or "Video".
        }
        if(type.startsWith("video/")) return size>=0 ? "Video · "+Formatter.formatShortFileSize(app,size) : "Video";
        return name!=null ? name : "Photo";
    }

    /** One request to the paired laptop. The reply and failure run on the worker thread. */
    private void call(String route, Map<String,?> fields, Reply reply, Failure failure) {
        Context app=getApplicationContext();
        worker.execute(() -> {
            HttpsURLConnection conn=null;
            try {
                conn=Link.open(app,route);
                int code=Link.exchange(conn,"application/json",new JSONObject(fields).toString().getBytes(StandardCharsets.UTF_8));
                String body=Link.read(conn);
                Outbox.reached(true);
                if(code==401){Link.saved(app).edit().clear().apply();throw new Answer("Your laptop removed this phone. Pair again.");}
                if(code==404) throw new Answer("Your laptop doesn't offer that yet.");
                if(code<200 || code>=300) throw new Answer("Laptop returned HTTP "+code+". Check pairing and the local AI.");
                reply.accept(new JSONObject(body.trim().isEmpty() ? "{}" : body));
            } catch(Answer | JSONException | GeneralSecurityException e) {
                failure.accept(e.getMessage(),false);
            } catch(Link.PairAgain | SSLHandshakeException e) {
                failure.accept(Link.problem(e),false);
            } catch(IOException e) {
                Outbox.reached(false);
                failure.accept(e.getMessage(),true);
            } finally {
                if(conn!=null) conn.disconnect();
            }
        });
    }
    private void refresh() {
        if(!Link.offers(this,"state")) return;
        String name=Link.name(this);
        call("state",Collections.<String,Object>emptyMap(),reply -> {
            String shown=summary(reply,name);
            boolean focus=reply.optBoolean("focus");
            ui(() -> {laptopStatus=shown;focusing=focus;showPairing();});
        },(problem,asleep) -> ui(() -> {laptopStatus="Laptop unavailable. Check pairing and Wi-Fi.";showPairing();}));
    }
    private static String summary(JSONObject info, String name) {
        String mood=info.optString("mood"), project=info.optString("project"), next=info.optString("next");
        return "Paired with "+name+(mood.isEmpty()?"":" · "+mood)+"\n"+(info.has("saved")?info.optInt("saved")+" saved items · ":"")+
                "Focus "+(info.optBoolean("focus")?"on":"off")+(project.isEmpty()?"":"\nProject: "+project)+(next.isEmpty()?"":"\nNext: "+next);
    }
    private void focus(boolean active) {
        Map<String,Object> fields=new HashMap<>();
        fields.put("request_id",UUID.randomUUID().toString());
        fields.put("active",active);
        focusButton.setEnabled(false);
        Context app=getApplicationContext();
        call("focus",fields,reply -> ui(() -> {
            focusing=active;
            focusButton.setEnabled(true);
            showPairing();
            handler.postDelayed(this::refresh,350);
        }),(problem,asleep) -> {
            Outbox.say(app,asleep ? "Your laptop seems to be asleep. Try again when it's awake." : problem,null);
            ui(() -> focusButton.setEnabled(true));
        });
    }
    private void pair(String text) {
        if(busy) return;
        Uri link=Uri.parse(text.trim());
        if("http".equals(link.getScheme())) {showOutcome(OLD_LINK);return;}
        boolean pip="pip".equals(link.getScheme()) && "pair".equals(link.getHost());
        String base=pip?Link.laptopAddress(link.getQueryParameter("u")):null, code=pip?link.getQueryParameter("c"):null,
            pin=pip?link.getQueryParameter("f"):null, named=pip?link.getQueryParameter("n"):null;
        if(base==null || code==null || !code.matches("[A-Za-z0-9_-]{16,64}") || pin==null || !pin.matches("[0-9A-Fa-f]{64}")) {
            showOutcome("This isn't a complete Pip pairing link. "+HOW_TO_PAIR);return;
        }
        String fingerprint=pin.toLowerCase(Locale.ROOT), name=named==null || named.trim().isEmpty() ? "your laptop" : named.trim();
        busy=true; showOutcome("Contacting Pip…");
        Context app=getApplicationContext();
        worker.execute(() -> {
            HttpsURLConnection conn=null;
            try {
                conn=Link.request(base,fingerprint,"pair");
                int status=Link.exchange(conn,"application/json",new JSONObject().put("code",code).toString().getBytes(StandardCharsets.UTF_8));
                String body=Link.read(conn);
                if(status==401) throw new IOException("This code expired or was already used. Show a new code on your laptop.");
                if(status==409) throw new IOException(new JSONObject(body).optString("error","Your laptop refused this phone."));
                if(status==400) throw new IOException("Your laptop couldn't read this code. Show a new code on your laptop.");
                if(status!=201) throw new IOException("Laptop returned HTTP "+status+". Check pairing and the local AI.");
                JSONObject device=new JSONObject(body);
                if(!"phone".equals(device.optString("role"))) throw new IOException("This code isn't for a phone. Show a phone pairing code on your laptop.");
                Set<String> features=new HashSet<>();
                JSONArray offered=device.getJSONArray("features");
                for(int i=0;i<offered.length();i++) features.add(offered.getString(i));
                String[] sealed=Link.seal(device.getString("token"));
                if(!Link.saved(app).edit().clear().putString("url",base).putString("fingerprint",fingerprint).putString("device",device.getString("id"))
                        .putString("token_iv",sealed[0]).putString("sealed_token",sealed[1]).putString("name",name).putStringSet("features",features).commit())
                    throw new IOException("This phone couldn't save the pairing. Pair again.");
                getPreferences(0).edit().remove("link").apply();
                Outbox.reached(true);
                // Captures waiting for this laptop go now.
                Outbox.retry(app);
                ui(() -> {
                    laptopStatus=null;
                    pairing.setText("");
                    showOutcome("Paired with "+name+".");
                    render();
                    refresh();
                });
            } catch(Exception e){ui(() -> showOutcome(Link.problem(e)));}
            finally {if(conn!=null)conn.disconnect();ui(() -> busy=false);}
        });
    }
}
