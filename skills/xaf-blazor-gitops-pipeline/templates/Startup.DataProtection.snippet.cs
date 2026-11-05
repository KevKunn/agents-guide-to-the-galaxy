// End of Startup.ConfigureServices of the Blazor.Server host.
// appsettings.json: "DataProtection": { "KeyRingPath": "" }   (empty = framework default)
using Microsoft.AspNetCore.DataProtection;

        var keyRingPath = Configuration["DataProtection:KeyRingPath"];
        if(!string.IsNullOrEmpty(keyRingPath)) {
            services.AddDataProtection()
                .PersistKeysToFileSystem(new DirectoryInfo(keyRingPath))
                .SetApplicationName("{{APPLICATION_NAME}}");
        }
