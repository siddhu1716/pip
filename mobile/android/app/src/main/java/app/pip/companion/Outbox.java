package app.pip.companion;

import android.content.Context;
import android.content.SharedPreferences;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Matrix;
import android.media.ExifInterface;
import android.os.Handler;
import android.os.Looper;
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import java.util.UUID;
import java.util.concurrent.ExecutionException;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.TimeoutException;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.function.Consumer;
import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

/**
 * Captures wait in app-private storage until the paired laptop saves them, and the chat that shows them.
 * One deliverer in the process sends them, oldest first.
 */
final class Outbox {
    static final String PAIR_FIRST = "Pair Pip with your laptop first.";
    static final List<String> MEDIA = Arrays.asList("image/png","image/jpeg","video/mp4","video/quicktime");
    static final int NOTE_BYTES = 4096;
    /** How a delivery run ended. */
    static final int EMPTY = 0, RETRY = 1, STOP = 2;
    private static final int TEXT_CHARS = 65536, TEXT_BYTES = 262144, HISTORY = 200, SHOWN = 2000;
    private static final long PICTURE_BYTES = 16L<<20, MOVIE_BYTES = 64L<<20;
    private static final int UNREACHABLE = -1, UNPAIRED = -2, UNREADABLE = -3;

    /** One message in the chat. A capture also names its queued item and how far it got. */
    static final class Entry {
        final String id, who, text, type, item, status, action;
        final long size;

        Entry(String id, String who, String text, String type, String item, String status, String action, long size) {
            this.id=id; this.who=who; this.text=text; this.type=type; this.item=item; this.status=status; this.action=action; this.size=size;
        }
        boolean mine() { return "me".equals(who); }
        Entry with(String state) { return new Entry(id,who,text,type,item,state,action,size); }
        JSONObject json() throws JSONException {
            return new JSONObject().put("id",id).put("who",who).put("text",text).putOpt("type",type).putOpt("item",item)
                .putOpt("status",status).putOpt("action",action).put("size",size);
        }
        static Entry of(JSONObject o) {
            return new Entry(o.optString("id"),o.optString("who"),o.optString("text"),optional(o,"type"),optional(o,"item"),
                optional(o,"status"),optional(o,"action"),o.optLong("size"));
        }
        private static String optional(JSONObject o, String key) { return o.has(key) ? o.optString(key) : null; }
    }

    private interface Body { long write(File file) throws IOException; }
    interface Source { InputStream open() throws IOException; }

    private static final Object LOCK = new Object();
    private static List<Entry> history;
    private static final ExecutorService DELIVERY = Executors.newSingleThreadExecutor();
    private static final AtomicBoolean asked = new AtomicBoolean();
    private static final Handler MAIN = new Handler(Looper.getMainLooper());
    private static volatile String sending;
    private static volatile boolean reachable;
    private static volatile Runnable listener;
    private static long lastStamp;

    private Outbox() {}

    static void listen(Runnable change) { listener=change; }
    static void unlisten(Runnable change) { if(listener==change) listener=null; }
    private static void changed() { Runnable change=listener; if(change!=null) MAIN.post(change); }

    /** The queued item being sent now, if any. */
    static String sending() { return sending; }
    /** Whether the laptop answered the last request. */
    static boolean reachable() { return reachable; }
    static void reached(boolean answered) { reachable=answered; changed(); }

    private static SharedPreferences state(Context context) { return context.getSharedPreferences("outbox",Context.MODE_PRIVATE); }
    /** Captures are waiting because the last attempt couldn't reach the laptop. */
    static boolean stalled(Context context) { return state(context).getBoolean("stalled",false); }
    /** The laptop refused this phone's pairing. Nothing is sent until the phone pairs again or the user retries. */
    static boolean pairAgain(Context context) { return state(context).getBoolean("pair_again",false); }

    private static File folder(Context context, String name) {
        File folder=new File(context.getFilesDir(),name);
        folder.mkdirs();
        return folder;
    }
    private static File queue(Context context) { return folder(context,"outbox"); }
    private static File refused(Context context) { return folder(context,"refused"); }
    static File thumbnail(Context context, String item) { return new File(folder(context,"thumbs"),item+".jpg"); }

    /** Captures waiting for the paired laptop, oldest first. Each belongs to the laptop it was sent to. */
    static List<File> waiting(Context context) {
        List<File> items=new ArrayList<>();
        String laptop=Link.laptop(context);
        File[] found=laptop.isEmpty() ? null : new File(queue(context),laptop).listFiles();
        if(found!=null) items.addAll(Arrays.asList(found));
        Collections.sort(items);
        return items;
    }
    /** Captures waiting for a laptop this phone is no longer paired with. */
    static int others(Context context) {
        String laptop=Link.laptop(context);
        int count=0;
        File[] laptops=queue(context).listFiles();
        if(laptops!=null) for(File folder:laptops) {
            String[] items=folder.getName().startsWith(".") || folder.getName().equals(laptop) ? null : folder.list();
            if(items!=null) count+=items.length;
        }
        return count;
    }
    static int refusedCount(Context context) { String[] items=refused(context).list(); return items==null ? 0 : items.length; }

    /** Keeps text or a link for the laptop. */
    static Entry text(Context context, String text) throws IOException {
        String words=text.trim();
        byte[] bytes=words.getBytes(StandardCharsets.UTF_8);
        if(words.isEmpty() || words.codePointCount(0,words.length())>TEXT_CHARS || bytes.length>TEXT_BYTES)
            throw new IOException("Send between 1 and 65,536 characters.");
        return keep(context,"text/plain","",words,file -> {write(file,bytes);return bytes.length;});
    }

    /** Keeps a photo or video for the laptop as it was captured, with an optional note. */
    static Entry media(Context context, InputStream input, String type, String note) throws IOException {
        if(!MEDIA.contains(type)) throw new IOException("Share a PNG or JPEG photo, an MP4 or MOV video, or a link.");
        long limit=type.startsWith("video/") ? MOVIE_BYTES : PICTURE_BYTES;
        return keep(context,type,note.trim(),note.trim(),file -> copy(input,file,limit));
    }

    /** Writes the capture in full before anything tries to send it. A folder appears in the queue only once complete. */
    private static Entry keep(Context context, String type, String note, String shown, Body body) throws IOException {
        String laptop=Link.laptop(context);
        if(laptop.isEmpty()) throw new IOException(PAIR_FIRST);
        if(note.getBytes(StandardCharsets.UTF_8).length>NOTE_BYTES) throw new IOException("This note is too long.");
        File root=queue(context), stage=new File(root,".stage-"+UUID.randomUUID());
        tidy(root);
        String item=stamp()+"-"+UUID.randomUUID();
        boolean kept=false;
        try {
            if(!stage.mkdir()) throw new IOException("Pip couldn't keep this on your phone.");
            File content=new File(stage,"body");
            long size=body.write(content);
            write(new File(stage,"item.json"),new JSONObject().put("type",type).put("note",note).toString().getBytes(StandardCharsets.UTF_8));
            if(type.startsWith("image/")) {
                Bitmap preview=preview(() -> new FileInputStream(content),720);
                if(preview!=null) try(OutputStream out=new FileOutputStream(thumbnail(context,item))){preview.compress(Bitmap.CompressFormat.JPEG,82,out);}
            }
            File destination=new File(root,laptop);
            destination.mkdirs();
            if(!stage.renameTo(new File(destination,item))) throw new IOException("Pip couldn't keep this on your phone.");
            kept=true;
            Entry entry=new Entry(UUID.randomUUID().toString(),"me",shorter(shown),type,item,"waiting",null,size);
            add(context,entry);
            DeliveryJob.schedule(context);
            return entry;
        } catch(JSONException e) {
            throw new IOException(e.getMessage());
        } finally {
            delete(stage);
            if(!kept) thumbnail(context,item).delete();
        }
    }

    private static synchronized String stamp() {
        lastStamp=Math.max(System.currentTimeMillis(),lastStamp+1);
        return String.format(Locale.ROOT,"%013d",lastStamp);
    }
    /** Removes copies an interrupted capture left behind. */
    private static void tidy(File root) {
        long old=System.currentTimeMillis()-3600000L;
        File[] found=root.listFiles();
        if(found!=null) for(File file:found) if(file.getName().startsWith(".stage-") && file.lastModified()<old) delete(file);
    }
    private static long copy(InputStream input, File file, long limit) throws IOException {
        long total=0;
        try(FileOutputStream out=new FileOutputStream(file)){
            byte[] buffer=new byte[65536];
            for(int n;(n=input.read(buffer))!=-1;) {
                total+=n;
                if(total>limit) throw new IOException("This file is too large. Photos can be up to 16 MB and videos up to 64 MB.");
                out.write(buffer,0,n);
            }
            out.getFD().sync();
        }
        if(total==0) throw new IOException("This file is empty.");
        return total;
    }
    private static void write(File file, byte[] bytes) throws IOException {
        try(FileOutputStream out=new FileOutputStream(file)){out.write(bytes);out.getFD().sync();}
    }
    private static byte[] read(File file) throws IOException {
        try(InputStream input=new FileInputStream(file)){
            ByteArrayOutputStream out=new ByteArrayOutputStream();
            byte[] buffer=new byte[16384];
            for(int n;(n=input.read(buffer))!=-1;) out.write(buffer,0,n);
            return out.toByteArray();
        }
    }
    static void delete(File file) {
        File[] children=file.listFiles();
        if(children!=null) for(File child:children) delete(child);
        file.delete();
    }
    private static String shorter(String text) {
        if(text.length()<=SHOWN) return text;
        int end=Character.isHighSurrogate(text.charAt(SHOWN-1)) ? SHOWN-1 : SHOWN;
        return text.substring(0,end)+"…";
    }

    /** A small upright copy of a picture, or null. The original goes to the laptop unchanged. */
    static Bitmap preview(Source source, int longest) {
        try {
            BitmapFactory.Options bounds=new BitmapFactory.Options();
            bounds.inJustDecodeBounds=true;
            try(InputStream input=source.open()){BitmapFactory.decodeStream(input,null,bounds);}
            if(bounds.outWidth<=0 || bounds.outHeight<=0) return null;
            BitmapFactory.Options scaled=new BitmapFactory.Options();
            scaled.inSampleSize=1;
            while(Math.max(bounds.outWidth,bounds.outHeight)/(scaled.inSampleSize*2)>=longest) scaled.inSampleSize*=2;
            Bitmap picture;
            try(InputStream input=source.open()){picture=BitmapFactory.decodeStream(input,null,scaled);}
            if(picture==null) return null;
            Matrix matrix=new Matrix();
            float scale=Math.min(1f,(float)longest/Math.max(picture.getWidth(),picture.getHeight()));
            matrix.postScale(scale,scale);
            matrix.postRotate(turn(source));
            return Bitmap.createBitmap(picture,0,0,picture.getWidth(),picture.getHeight(),matrix,true);
        } catch(IOException | RuntimeException e) {
            // A picture this phone can't decode still goes to the laptop. The chat shows "Photo" instead.
            return null;
        }
    }
    private static int turn(Source source) {
        try(InputStream input=source.open()){
            if(input==null) return 0;
            switch(new ExifInterface(input).getAttributeInt(ExifInterface.TAG_ORIENTATION,ExifInterface.ORIENTATION_NORMAL)) {
                case ExifInterface.ORIENTATION_ROTATE_90: return 90;
                case ExifInterface.ORIENTATION_ROTATE_180: return 180;
                case ExifInterface.ORIENTATION_ROTATE_270: return 270;
                default: return 0;
            }
        } catch(IOException | RuntimeException e) {return 0;}
    }

    private static File chat(Context context) { return new File(context.getFilesDir(),"chat.json"); }
    private static List<Entry> loaded(Context context) {
        if(history==null) {
            history=new ArrayList<>();
            try {
                JSONArray saved=new JSONArray(new String(read(chat(context)),StandardCharsets.UTF_8));
                for(int i=0;i<saved.length();i++) history.add(Entry.of(saved.getJSONObject(i)));
            } catch(IOException | JSONException e) {
                // A new install starts with an empty chat.
            }
        }
        return history;
    }
    private static void store(Context context) {
        try {
            JSONArray all=new JSONArray();
            for(Entry entry:history) all.put(entry.json());
            File file=chat(context), next=new File(file.getPath()+".new");
            write(next,all.toString().getBytes(StandardCharsets.UTF_8));
            if(!next.renameTo(file)) next.delete();
        } catch(IOException | JSONException e) {
            // The chat stays in memory until the next change. Captures are kept on their own.
        }
    }
    static List<Entry> history(Context context) { synchronized(LOCK){return new ArrayList<>(loaded(context));} }
    static String status(Context context, String item) {
        for(Entry entry:history(context)) if(item.equals(entry.item)) return entry.status;
        return null;
    }
    private static void add(Context context, Entry entry) {
        synchronized(LOCK){
            List<Entry> all=loaded(context);
            all.add(entry);
            while(all.size()>HISTORY) {
                Entry old=all.remove(0);
                if(old.item!=null) thumbnail(context,old.item).delete();
            }
            store(context);
        }
        changed();
    }
    /** A message from Pip. The action "pair" offers pairing. */
    static void say(Context context, String text, String action) {
        add(context,new Entry(UUID.randomUUID().toString(),"pip",shorter(text),null,null,null,action,0));
    }
    /** A question the user asked. Questions aren't queued. */
    static void asked(Context context, String question) {
        add(context,new Entry(UUID.randomUUID().toString(),"me",shorter(question),null,null,null,null,0));
    }
    private static void mark(Context context, String item, String status) {
        synchronized(LOCK){
            List<Entry> all=loaded(context);
            for(int i=0;i<all.size();i++) if(item.equals(all.get(i).item)) {all.set(i,all.get(i).with(status));store(context);break;}
        }
        changed();
    }
    /** Removes a capture the laptop refused, and its message. */
    static void remove(Context context, Entry entry) {
        delete(new File(refused(context),entry.item));
        thumbnail(context,entry.item).delete();
        synchronized(LOCK){loaded(context).removeIf(e -> e.id.equals(entry.id));store(context);}
        changed();
    }
    static void removeRefused(Context context) {
        File[] items=refused(context).listFiles();
        if(items!=null) for(File item:items) {delete(item);thumbnail(context,item.getName()).delete();}
        synchronized(LOCK){loaded(context).removeIf(e -> "refused".equals(e.status));store(context);}
        changed();
    }

    /** Tries the paired laptop again, also after it refused the pairing. */
    static void retry(Context context) {
        state(context).edit().remove("pair_again").apply();
        changed();
        deliver(context);
    }
    /** Sends waiting captures soon. A run that hasn't started yet sends new ones too. */
    static void deliver(Context context) {
        Context app=context.getApplicationContext();
        if(asked.compareAndSet(false,true)) DELIVERY.execute(() -> {
            asked.set(false);
            if(run(app)==RETRY) DeliveryJob.schedule(app);
            else DeliveryJob.cancel(app);
        });
    }
    /** Sends waiting captures for a background job, then reports how the run ended. */
    static void deliver(Context context, Consumer<Integer> done) {
        Context app=context.getApplicationContext();
        DELIVERY.execute(() -> done.accept(run(app)));
    }
    /** Waits up to the given time for the runs already asked for. */
    static void await(long millis) {
        try {DELIVERY.submit(() -> {}).get(millis,TimeUnit.MILLISECONDS);}
        catch(ExecutionException | TimeoutException e) {/* Still sending. */}
        catch(InterruptedException e) {Thread.currentThread().interrupt();}
    }

    private static int run(Context context) {
        if(!Link.paired(context) || pairAgain(context)) return STOP;
        SharedPreferences state=state(context);
        boolean stalled=state.getBoolean("stalled",false);
        String name=Link.name(context);
        Set<String> tried=new HashSet<>();
        int delivered=0, result=EMPTY;
        for(List<File> items=waiting(context);!items.isEmpty();items=waiting(context)) {
            File item=items.get(0);
            String id=item.getName();
            if(!tried.add(id)) {result=RETRY;break;}
            sending=id;
            changed();
            int status=send(context,item);
            sending=null;
            if(status>=0) reachable=true;
            if(status==201) {
                mark(context,id,"delivered");
                delete(item);
                delivered++;
            } else if(status==400 || status==411 || status==413 || status==415 || status==UNREADABLE) {
                // Sending it again would fail the same way. Set it aside so later captures still go.
                mark(context,id,"refused");
                if(!item.renameTo(new File(refused(context),id))) delete(item);
            } else if(status==401) {
                Link.saved(context).edit().clear().apply();
                say(context,"Your laptop removed this phone. Pair again.",null);
                result=STOP;
                break;
            } else if(status==403 || status==409 || status==UNPAIRED) {
                state.edit().putBoolean("pair_again",true).apply();
                result=STOP;
                break;
            } else {
                if(status==UNREACHABLE) reachable=false;
                result=RETRY;
                break;
            }
        }
        int drained=state.getInt("drained",0)+(stalled ? delivered : 0);
        SharedPreferences.Editor next=state.edit();
        if(result==EMPTY) {
            if(drained>0) say(context,"Delivered "+drained+(drained==1 ? " save to " : " saves to ")+name+".",null);
            next.putBoolean("stalled",false).putInt("drained",0);
        } else {
            if(result==RETRY) next.putBoolean("stalled",true);
            next.putInt("drained",drained);
        }
        next.apply();
        changed();
        return result;
    }
    /** Returns the laptop's HTTP status, or why there is none. */
    private static int send(Context context, File item) {
        JSONObject meta;
        try {meta=new JSONObject(new String(read(new File(item,"item.json")),StandardCharsets.UTF_8));}
        catch(IOException | JSONException e) {return UNREADABLE;}
        File body=new File(item,"body");
        if(!body.isFile()) return UNREADABLE;
        try {return Link.capture(context,body,meta.optString("type"),meta.optString("note"));}
        catch(Link.PairAgain e) {return UNPAIRED;}
        catch(IOException e) {return Link.wrongCertificate(e) ? UNPAIRED : UNREACHABLE;}
        catch(GeneralSecurityException e) {return UNREACHABLE;}
    }
}
