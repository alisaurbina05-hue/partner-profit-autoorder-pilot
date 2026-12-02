using System;
using System.Collections.Generic;
using System.Net;
using System.Text;

public static class VendorTransport
{
    private static readonly HashSet<string> ReadEndpoints = new HashSet<string>(StringComparer.Ordinal)
    {
        "GetCompanies",
        "GetVendingMachines",
        "GetVMStates",
        "GetSales",
        "GetEvents",
        "GetGoods",
        "GetIngredients",
        "GetFormulations",
        "GetFormulationById",
        "GetGoodsMatrices",
        "GetGoodsMatrixById",
        "GetVendingMachineRemains"
    };

    public static int Main(string[] args)
    {
        if (args.Length != 1 || !ReadEndpoints.Contains(args[0])) return 2;
        string body = Console.In.ReadToEnd();
        try
        {
            using (var client = new WebClient { Encoding = Encoding.UTF8 })
            {
                string response = client.UploadString(
                    "https://api2.kit-invest.ru/APIService.svc/" + args[0],
                    "POST",
                    body
                );
                Console.OutputEncoding = Encoding.UTF8;
                Console.Write(response);
            }
            return 0;
        }
        catch
        {
            return 3;
        }
    }
}
