package app.pip.companion;

import android.content.ContentProvider;
import android.content.ContentValues;
import android.content.Context;
import android.database.Cursor;
import android.database.MatrixCursor;
import android.net.Uri;
import android.os.ParcelFileDescriptor;
import android.provider.OpenableColumns;
import java.io.File;
import java.io.FileNotFoundException;

/** Lets the camera app write the photo the user takes in the chat. It serves only Pip's camera folder and isn't exported. */
public final class CameraFiles extends ContentProvider {
    static final String AUTHORITY = "app.pip.companion.camera";

    static File folder(Context context) {
        File folder=new File(context.getCacheDir(),"camera");
        folder.mkdirs();
        return folder;
    }
    static Uri uri(File photo) { return new Uri.Builder().scheme("content").authority(AUTHORITY).appendPath(photo.getName()).build(); }

    private File photo(Uri uri) throws FileNotFoundException {
        String name=uri.getLastPathSegment();
        if(uri.getPathSegments().size()!=1 || name==null || !name.matches("[0-9a-f-]{36}\\.jpg")) throw new FileNotFoundException("Not a Pip camera photo.");
        return new File(folder(getContext()),name);
    }

    @Override public boolean onCreate() { return true; }
    @Override public ParcelFileDescriptor openFile(Uri uri, String mode) throws FileNotFoundException {
        return ParcelFileDescriptor.open(photo(uri),ParcelFileDescriptor.parseMode(mode));
    }
    @Override public String getType(Uri uri) { return "image/jpeg"; }
    @Override public Cursor query(Uri uri, String[] projection, String selection, String[] args, String order) {
        File photo;
        try {photo=photo(uri);} catch(FileNotFoundException e) {return null;}
        MatrixCursor found=new MatrixCursor(new String[]{OpenableColumns.DISPLAY_NAME,OpenableColumns.SIZE});
        found.addRow(new Object[]{photo.getName(),photo.length()});
        return found;
    }
    @Override public Uri insert(Uri uri, ContentValues values) { return null; }
    @Override public int update(Uri uri, ContentValues values, String selection, String[] args) { return 0; }
    @Override public int delete(Uri uri, String selection, String[] args) { return 0; }
}
