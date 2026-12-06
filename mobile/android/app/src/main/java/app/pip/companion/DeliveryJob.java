package app.pip.companion;

import android.app.job.JobInfo;
import android.app.job.JobParameters;
import android.app.job.JobScheduler;
import android.app.job.JobService;
import android.content.ComponentName;
import android.content.Context;

/** Sends waiting captures while Pip isn't on screen. Android runs it only with a network and forgets it on restart. */
public final class DeliveryJob extends JobService {
    static final int SOON = 1, PERIODIC = 2;

    /** Tries once a network is available, then every 15 minutes, until nothing waits. */
    static void schedule(Context context) {
        JobScheduler jobs=context.getSystemService(JobScheduler.class);
        ComponentName service=new ComponentName(context,DeliveryJob.class);
        if(jobs.getPendingJob(SOON)==null)
            jobs.schedule(new JobInfo.Builder(SOON,service).setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY).build());
        if(jobs.getPendingJob(PERIODIC)==null)
            jobs.schedule(new JobInfo.Builder(PERIODIC,service).setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY)
                .setPeriodic(15*60*1000L).build());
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
