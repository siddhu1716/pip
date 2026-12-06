package app.pip.companion;

import android.app.Activity;
import android.content.Context;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.Parcelable;
import android.widget.Toast;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.List;

/** Keeps what another app shares for the laptop and confirms with a toast, without opening the chat. */
public final class ShareActivity extends Activity {
    private static final String NOTHING = "Share a link, a photo or a video.";

    @Override protected void onCreate(Bundle state) {
        super.onCreate(state);
        Context app=getApplicationContext();
        if(!Link.paired(app)) {
            toast(app,Outbox.PAIR_FIRST);
            startActivity(new Intent(app,PipActivity.class).putExtra(PipActivity.SETTINGS,true)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TOP | Intent.FLAG_ACTIVITY_SINGLE_TOP));
            finish();
            return;
        }
        Intent shared=getIntent();
        new Thread(() -> {
            List<String> items=new ArrayList<>();
            String problem=keep(app,shared,items);
            // Permission to read what was shared ends with this screen, so it closes once everything is copied.
            runOnUiThread(this::finish);
            if(!items.isEmpty()) {
                Outbox.deliver(app);
                Outbox.await(4000);
            }
            toast(app,problem!=null ? problem : outcome(app,items));
        },"Pip share").start();
    }

    /** Keeps each shared item and returns what went wrong, if anything did. */
    private static String keep(Context app, Intent shared, List<String> items) {
        String action=shared.getAction(), type=shared.getType()==null ? "" : shared.getType();
        try {
            CharSequence text=shared.getCharSequenceExtra(Intent.EXTRA_TEXT);
            List<Uri> files=new ArrayList<>();
            if(Intent.ACTION_SEND_MULTIPLE.equals(action)) {
                // The sending app decides what the list holds, so each item is checked, not cast.
                ArrayList<?> streams=shared.getParcelableArrayListExtra(Intent.EXTRA_STREAM);
                if(streams!=null) for(Object stream:streams) if(stream instanceof Uri) files.add((Uri)stream);
            } else if(Intent.ACTION_SEND.equals(action) && !type.startsWith("text/")) {
                Parcelable stream=shared.getParcelableExtra(Intent.EXTRA_STREAM);
                if(stream instanceof Uri) files.add((Uri)stream);
            }
            if(files.isEmpty()) {
                if(!Intent.ACTION_SEND.equals(action) || text==null) return NOTHING;
                items.add(Outbox.text(app,text.toString()).item);
                return null;
            }
            // Some apps add a caption to a picture. It goes along as the note when it fits.
            String note=text==null || text.toString().getBytes(StandardCharsets.UTF_8).length>Outbox.NOTE_BYTES ? "" : text.toString();
            String problem=null;
            for(Uri file:files) {
                try {items.add(media(app,file,type,note));}
                catch(IOException | RuntimeException e) {problem=reason(e);}
            }
            return problem;
        } catch(IOException | RuntimeException e) {
            return reason(e);
        }
    }

    /** Another app's provider can fail in any way, with or without a message. */
    private static String reason(Exception e) {
        return e.getMessage()!=null ? e.getMessage() : "The shared file is unavailable.";
    }

    private static String media(Context app, Uri file, String shared, String note) throws IOException {
        // Only files another app shares. Pip's own files or a path could otherwise point into Pip's storage.
        String authority=file.getAuthority()==null ? "" : file.getAuthority();
        if(!"content".equals(file.getScheme()) || authority.startsWith(app.getPackageName())) throw new IOException("Choose a shared media file.");
        String type=app.getContentResolver().getType(file);
        if(!Outbox.MEDIA.contains(type)) type=shared;
        try(InputStream input=app.getContentResolver().openInputStream(file)){
            if(input==null) throw new IOException("The shared file is unavailable.");
            return Outbox.media(app,input,type,note).item;
        }
    }

    private static String outcome(Context app, List<String> items) {
        boolean sent=true;
        for(String item:items) {
            String status=Outbox.status(app,item);
            if("refused".equals(status)) return "Your laptop couldn't save this.";
            sent&="delivered".equals(status);
        }
        return sent ? "Sent to Pip ✓" : "Saved. Pip will send it when your laptop is awake.";
    }

    private static void toast(Context app, String message) {
        new Handler(Looper.getMainLooper()).post(() -> Toast.makeText(app,message,Toast.LENGTH_LONG).show());
    }
}
