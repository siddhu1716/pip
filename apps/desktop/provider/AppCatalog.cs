using System;
using System.Collections.Generic;
using System.Text;
using System.Web.Script.Serialization;

internal static class AppCatalog {
    [STAThread]
    static int Main() {
        try {
            dynamic shell=Activator.CreateInstance(Type.GetTypeFromProgID("Shell.Application",true));
            dynamic folder=shell.NameSpace("shell:AppsFolder");
            var apps=new List<object>();
            foreach(dynamic item in folder.Items()) {
                string name=item.Name, id=item.Path;
                if(!String.IsNullOrWhiteSpace(name) && !String.IsNullOrWhiteSpace(id))
                    apps.Add(new { Name=name, AppID=id });
            }
            Console.OutputEncoding=new UTF8Encoding(false);
            Console.Write(new JavaScriptSerializer().Serialize(apps));
            return 0;
        } catch(Exception) {return 1;}
    }
}
