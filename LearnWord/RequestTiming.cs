using Microsoft.Extensions.DependencyInjection;
using System.Diagnostics;
using Microsoft.AspNetCore.Builder;
using Microsoft.AspNetCore.Http;
using Microsoft.AspNetCore.Routing;
using Microsoft.AspNetCore.Routing.Template;
using Microsoft.Extensions.Logging;

internal static class RequestTiming
{
    // Ocelot doesn't expose MVC endpoints. Match only server-defined templates,
    // never substitute actual path values or include the query string.
    internal static Func<PathString, string> GatewayRoutes(IEnumerable<string> routes)
    {
        var matchers = routes.Distinct().Select(route =>
            (route, matcher: new TemplateMatcher(TemplateParser.Parse(route), new RouteValueDictionary()))).ToArray();
        return path =>
        {
            var values = new RouteValueDictionary();
            foreach (var entry in matchers)
                if (entry.matcher.TryMatch(path, values)) return entry.route;
            return "unmatched";
        };
    }

    internal static void UseRequestTiming(this WebApplication app, Func<PathString, string>? gatewayRoutes = null)
    {
        var logger = app.Services.GetRequiredService<ILoggerFactory>().CreateLogger("LearnWord.RequestTiming");
        app.Use(async (context, next) =>
        {
            var path = context.Request.Path;
            if (path == "/health" || !logger.IsEnabled(LogLevel.Information))
            {
                await next(context);
                return;
            }
            var route = gatewayRoutes?.Invoke(path)
                ?? (context.GetEndpoint() as RouteEndpoint)?.RoutePattern.RawText ?? "unmatched";
            var method = context.Request.Method switch
            {
                "GET" or "POST" or "PATCH" or "PUT" or "DELETE" or "OPTIONS" or "HEAD" => context.Request.Method,
                _ => "OTHER"
            };
            var start = Stopwatch.GetTimestamp();
            var completed = false;
            try
            {
                await next(context);
                completed = true;
            }
            finally
            {
                var status = context.RequestAborted.IsCancellationRequested ? 499 :
                    completed ? context.Response.StatusCode : 500;
                logger.LogInformation("Request timing Service={Service} Method={Method} Route={Route} Status={Status} DurationMs={DurationMs} TraceId={TraceId}",
                    app.Environment.ApplicationName, method, route, status,
                    (long)Stopwatch.GetElapsedTime(start).TotalMilliseconds, Activity.Current?.TraceId.ToString());
            }
        });
    }
}
