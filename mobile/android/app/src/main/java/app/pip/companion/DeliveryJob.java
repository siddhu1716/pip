package app.pip.companion;

import android.app.job.JobInfo;
import android.app.job.JobParameters;
import android.app.job.JobScheduler;
import android.app.job.JobService;
import android.content.ComponentName;
import android.content.Context;
import android.net.NetworkCapabilities;
import android.net.NetworkRequest;
import android.os.Build;

/** Sends waiting captures while Pip isn't on screen. Android runs it only with a network and forgets it on restart. */
public final class DeliveryJob extends JobService {
    static final int SOON = 1, PERIODIC = 2;

    /** Tries once a network is available, then every 15 minutes, until nothing waits. */
    static void schedule(Context context) {
        JobScheduler jobs=context.getSystemService(JobScheduler.class);
        ComponentName service=new ComponentName(context,DeliveryJob.class);
        if(jobs.getPendingJob(SOON)==null)
            jobs.schedule(anyNetwork(new JobInfo.Builder(SOON,service)).build());
        if(jobs.getPendingJob(PERIODIC)==null)
            jobs.schedule(anyNetwork(new JobInfo.Builder(PERIODIC,service)).setPeriodic(15*60*1000L).build());
    }

    /** NETWORK_TYPE_ANY also waits until Android confirms internet access, which Wi-Fi that reaches only the laptop never gets. */
    private static JobInfo.Builder anyNetwork(JobInfo.Builder job) {
        if(Build.VERSION.SDK_INT<28) return job.setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY);
        return job.setRequiredNetwork(new NetworkRequest.Builder().addCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET)
            .removeCapability(NetworkCapabilities.NET_CAPABILITY_NOT_VPN).removeCapability(NetworkCapabilities.NET_CAPABILITY_NOT_RESTRICTED).build());
    }

    static void cancel(Context context) {
        JobScheduler jobs=context.getSystemService(JobScheduler.class);
        jobs.cancel(SOON);
        jobs.cancel(PERIODIC);
    }

    @Override public boolean onStartJob(JobParameters params) {
        Outbox.deliver(this,result -> {
            // A one-off run that couldn't reach the laptop runs again after Android's backoff.
            jobFinished(params,result==Outbox.RETRY && params.getJobId()==SOON);
            if(result!=Outbox.RETRY) cancel(this);
        });
        return true;
    }

    @Override public boolean onStopJob(JobParameters params) { return true; }
}
